#!/usr/bin/env python3
"""Junta ao resumo de uma época provisória (OCS) o que impede os pedidos sem slot.

Uso:  python3 tools/schedule_blk.py epoca.json OPOS27_x.csv [--cap 26] > saida.json
      (correr depois do schedule_oag.py, para os voos virem com a marca do OAG)

Regra de capacidade assumida: no máximo CAP movimentos (chegadas + partidas, de todos os tipos de voo)
em qualquer janela de 60 minutos (janelas de 5 em 5 minutos).

Cada rota com movs sem slot fica com  blk = [grupo, ...], um grupo por sentido, dia da semana e hora pedida:
  [A/D, dia (0=seg), 'HHMM' pedida, nº de datas, datas sem espaço hoje, datas sem espaço só com o que está no OAG,
   [[voo, A/D, aeroporto, companhia (ICAO), 'HHMM', nº de datas em que pesa, marca OAG ('Y','P','N' ou ''), % no OAG], ...], nº de outros voos]
«Só com o que está no OAG»: cada mov com slot conta pela fração da sua rota que está à venda no OAG
(rota a 43% conta 0,43; sem OAG conta 0; charters, carga e posicionamentos contam 1). É uma estimativa.
"""
import collections, csv, datetime as dt, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from schedule import IATA2ICAO, ocs_date

TOP = 12


def main(season, ocs, cap=26):
    d = json.load(open(season))
    d0, d1 = dt.date.fromisoformat(d['from']), dt.date.fromisoformat(d['to'])
    sale = {(r['c'], r['a']): r['sale'] for r in d['r'] if r.get('sale')}
    held = collections.defaultdict(list)      # data -> [(min, voo, A/D, aeroporto, cia, peso OAG, marca, %)]
    want = collections.defaultdict(set)       # (cia, aeroporto, A/D, dia, hora pedida) -> datas
    for r in csv.DictReader(open(ocs, encoding='utf-8-sig')):
        r = {k.strip(): (v or '').strip() for k, v in r.items() if k}
        sn = r.get('SERVICE NUMBER', '')
        if not sn or r.get('A/D') not in ('A', 'D'): continue
        c = sn[:2] if len(sn) > 2 and (sn[2] == ' ' or sn[2].isdigit()) else sn[:3]
        c = IATA2ICAO.get(c, c); ap = r.get('O/D', ''); ty = r.get('TY OP', '')[:1]
        days = []; x = max(ocs_date(r['START DATE']), d0)
        while x <= min(ocs_date(r['END DATE']), d1):
            if str(x.isoweekday()) in r.get('FREQ', ''): days.append(x)
            x += dt.timedelta(days=1)
        if not days: continue
        t = r.get('TIME', '')
        if t == '9999' or not t.isdigit():
            if ty in 'JCG' and r.get('REQ TIME', '').isdigit():
                for x in days: want[(c, ap, r['A/D'], x.weekday(), r['REQ TIME'])].add(x)
            continue
        s = sale.get((c, ap)) if ty in 'JG' else None
        if s and s[1]:
            f = s[0] / s[1]; k = 'N' if not s[0] else 'Y' if f >= 0.9 else 'P'; w = 1.0 if k == 'Y' else f
        else: f, k, w = 1, '', 1.0
        m = int(t[:2]) * 60 + int(t[2:])
        for x in days: held[x].append((m, ' '.join(sn.split()), r['A/D'], ap, c, w, k, round(min(f, 1) * 100)))
    blk = collections.defaultdict(list)
    for (c, ap, ad, wd, req), dates in want.items():
        t = int(req[:2]) * 60 + int(req[2:]); full = oagfull = 0; who = collections.Counter()
        for x in dates:
            hs = held.get(x, []); wins = range(t - 55, t + 1, 5)
            fw = [s for s in wins if sum(1 for h in hs if s <= h[0] < s + 60) >= cap]
            if any(sum(h[5] for h in hs if s <= h[0] < s + 60) + 1 > cap + 1e-9 for s in wins): oagfull += 1
            if fw:
                full += 1
                for h in hs:
                    if any(s <= h[0] < s + 60 for s in fw): who[(h[1], h[2], h[3], h[4], '%02d%02d' % divmod(h[0], 60), h[6], h[7])] += 1
        rank = sorted(who.items(), key=lambda kv: ({'N': 0, 'P': 1, '': 2, 'Y': 3}[kv[0][5]], -kv[1], kv[0][4]))
        by = [[k[0], k[1], k[2], k[3], k[4], n, k[5], k[6]] for k, n in rank[:TOP]]
        blk[(c, ap)].append([ad, wd, req, len(dates), full, oagfull, by, max(0, len(rank) - TOP)])
    for r in d['r']: r.pop('blk', None)
    done = set()
    for r in d['r']:
        k = (r['c'], r['a'])
        if k in blk and k not in done and (r.get('k') or 'J') in 'JG':
            r['blk'] = sorted(blk[k], key=lambda g: (g[1], g[0], g[2])); done.add(k)
    for r in d['r']:                                  # rotas só charter
        k = (r['c'], r['a'])
        if k in blk and k not in done: r['blk'] = sorted(blk[k], key=lambda g: (g[1], g[0], g[2])); done.add(k)
    d['cap'] = cap
    json.dump(d, sys.stdout, ensure_ascii=False, separators=(',', ':'))


if __name__ == '__main__':
    a = sys.argv[1:]; cap = 26
    if '--cap' in a: i = a.index('--cap'); cap = int(a[i + 1]); del a[i:i + 2]
    main(a[0], a[1], cap)
