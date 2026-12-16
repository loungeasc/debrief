#!/usr/bin/env python3
"""Junta ao resumo de uma época provisória (OCS) o que impede os pedidos sem slot.

Uso:  python3 tools/schedule_blk.py epoca.json OPOS27_x.csv > saida.json
      (correr depois do schedule_oag.py, para os voos virem com a marca do OAG)

Parâmetros de capacidade declarados do Porto (S27), em janelas deslizantes de 5 em 5 minutos:
  pista:    26 movs / 60 min · 16 chegadas / 60 min · 7 movs / 15 min · 4 chegadas / 15 min · 4 movs / 5 min
  terminal: 3 200 passageiros a chegar / 60 min · 3 850 a partir / 60 min (aqui contados em lugares: é um teto, não o fluxo real)
A placa (39 posições) não entra na conta.

Cada rota com movs sem slot fica com  blk = [grupo, ...], um grupo por sentido, dia da semana e hora pedida:
  [A/D, dia (0=seg), 'HHMM' pedida, nº de datas, datas sem espaço hoje, datas sem espaço só com o que está no OAG,
   [[voo, A/D, aeroporto, companhia (ICAO), 'HHMM', nº de datas em que pesa, marca OAG ('Y','P','N' ou ''), % no OAG], ...], nº de outros voos,
   {regra: nº de datas em que essa regra não deixa caber}]      regras: M60 A60 M15 A15 M5 PA PD
«Só com o que está no OAG»: cada mov com slot conta pela fração da sua rota que está à venda no OAG
(rota a 43% conta 0,43; sem OAG conta 0; charters, carga e posicionamentos contam 1). É uma estimativa.
"""
import collections, csv, datetime as dt, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from schedule import IATA2ICAO, ocs_date

TOP = 12
CAP = {'M60': 26, 'A60': 16, 'M15': 7, 'A15': 4, 'M5': 4, 'PA': 3200, 'PD': 3850}
# regra -> (minutos da janela, quem conta, o que soma)
RULES = {'M60': (60, 'AD', 'n'), 'A60': (60, 'A', 'n'), 'M15': (15, 'AD', 'n'), 'A15': (15, 'A', 'n'), 'M5': (5, 'AD', 'n'), 'PA': (60, 'A', 's'), 'PD': (60, 'D', 's')}


def main(season, ocs):
    d = json.load(open(season))
    d0, d1 = dt.date.fromisoformat(d['from']), dt.date.fromisoformat(d['to'])
    sale = {(r['c'], r['a']): r['sale'] for r in d['r'] if r.get('sale')}
    held = collections.defaultdict(list)      # data -> [(min, voo, A/D, aeroporto, cia, peso OAG, marca, %, lugares)]
    want = collections.defaultdict(dict)      # (cia, aeroporto, A/D, dia, hora pedida) -> {data: lugares}
    for r in csv.DictReader(open(ocs, encoding='utf-8-sig')):
        r = {k.strip(): (v or '').strip() for k, v in r.items() if k}
        sn = r.get('SERVICE NUMBER', '')
        if not sn or r.get('A/D') not in ('A', 'D'): continue
        c = sn[:2] if len(sn) > 2 and (sn[2] == ' ' or sn[2].isdigit()) else sn[:3]
        c = IATA2ICAO.get(c, c); ap = r.get('O/D', ''); ty = r.get('TY OP', '')[:1]
        seats = int(r.get('SEAT') or 0) if ty in 'JCG' else 0
        days = []; x = max(ocs_date(r['START DATE']), d0)
        while x <= min(ocs_date(r['END DATE']), d1):
            if str(x.isoweekday()) in r.get('FREQ', ''): days.append(x)
            x += dt.timedelta(days=1)
        if not days: continue
        t = r.get('TIME', '')
        if t == '9999' or not t.isdigit():
            if ty in 'JCG' and r.get('REQ TIME', '').isdigit():
                for x in days: want[(c, ap, r['A/D'], x.weekday(), r['REQ TIME'])][x] = seats
            continue
        s = sale.get((c, ap)) if ty in 'JG' else None
        if s and s[1]:
            f = s[0] / s[1]; k = 'N' if not s[0] else 'Y' if f >= 0.9 else 'P'; w = 1.0 if k == 'Y' else f
        else: f, k, w = 1, '', 1.0
        m = int(t[:2]) * 60 + int(t[2:])
        for x in days: held[x].append((m, ' '.join(sn.split()), r['A/D'], ap, c, w, k, round(min(f, 1) * 100), seats))
    blk = collections.defaultdict(list)
    for (c, ap, ad, wd, req), dates in want.items():
        t = int(req[:2]) * 60 + int(req[2:]) // 5 * 5; full = oagfull = 0; who = collections.Counter(); why = collections.Counter()
        for x, seats in dates.items():
            hs = held.get(x, []); hit = set(); oag = False
            for rule, (span, dirs, what) in RULES.items():
                if ad not in dirs: continue
                add = seats if what == 's' else 1; lim = CAP[rule]; bad = False
                for s0 in range(t - span + 5, t + 1, 5):
                    inw = [h for h in hs if s0 <= h[0] < s0 + span and h[2] in dirs]
                    val = lambda h, w: (h[8] if what == 's' else 1) * (h[5] if w else 1)
                    if sum(val(h, 0) for h in inw) + add > lim:
                        bad = True; hit.update(inw)
                    if sum(val(h, 1) for h in inw) + add > lim + 1e-9: oag = True
                if bad: why[rule] += 1
            if hit:
                full += 1
                for h in hit: who[(h[1], h[2], h[3], h[4], '%02d%02d' % divmod(h[0], 60), h[6], h[7])] += 1
            if oag: oagfull += 1
        rank = sorted(who.items(), key=lambda kv: ({'N': 0, 'P': 1, '': 2, 'Y': 3}[kv[0][5]], -kv[1], kv[0][4]))
        by = [[k[0], k[1], k[2], k[3], k[4], n, k[5], k[6]] for k, n in rank[:TOP]]
        blk[(c, ap)].append([ad, wd, req, len(dates), full, oagfull, by, max(0, len(rank) - TOP), dict(why)])
    for r in d['r']: r.pop('blk', None)
    done = set()
    for r in d['r']:
        k = (r['c'], r['a'])
        if k in blk and k not in done and (r.get('k') or 'J') in 'JG':
            r['blk'] = sorted(blk[k], key=lambda g: (g[1], g[0], g[2])); done.add(k)
    for r in d['r']:                                  # rotas só charter
        k = (r['c'], r['a'])
        if k in blk and k not in done: r['blk'] = sorted(blk[k], key=lambda g: (g[1], g[0], g[2])); done.add(k)
    d['cap'] = CAP
    json.dump(d, sys.stdout, ensure_ascii=False, separators=(',', ':'))


if __name__ == '__main__':
    main(*sys.argv[1:3])
