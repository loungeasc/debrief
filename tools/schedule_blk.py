#!/usr/bin/env python3
"""Junta ao resumo de uma época provisória (OCS) o que impede os pedidos sem slot.

Uso:  python3 tools/schedule_blk.py epoca.json OPOS27_x.csv [oag_detalhado.csv] > saida.json
      (correr depois do schedule_oag.py, para os voos virem com a marca do OAG)

Com o OAG detalhado (uma linha por voo e data: Local Dep/Arr Time, Time series = data), cada mov regular do OCS
é cruzado com um voo à venda: mesma companhia, rota, sentido e data, hora pedida mais próxima (até 2 horas).
Sem ele, usa-se a fração da rota que está no OAG.

Parâmetros de capacidade declarados do Porto (S27), em janelas deslizantes de 5 em 5 minutos:
  pista:    26 movs / 60 min · 16 chegadas / 60 min · 7 movs / 15 min · 4 chegadas / 15 min · 4 movs / 5 min
  terminal: 3 200 passageiros a chegar / 60 min · 3 850 a partir / 60 min (aqui contados em lugares: é um teto, não o fluxo real)
A placa (39 posições) não entra na conta.

Todas as rotas ficam com o mapa  hm  (ver abaixo). Cada rota com movs sem slot fica também com  blk = [grupo, ...], um grupo por sentido, dia da semana e hora pedida:
  [A/D, dia (0=seg), 'HHMM' pedida, nº de datas, datas sem espaço hoje, datas sem espaço só com o que está no OAG,
   [[voo, A/D, aeroporto, companhia (ICAO), 'HHMM', nº de datas em que pesa, marca OAG ('Y','P','N' ou ''), % no OAG,
     semanas em que pesa, semanas em que pesa e está à venda, (semanas em que está à venda mas a outra hora, 'HHMM' a que está à venda)], ...], 0,
   {regra: semanas em que essa regra não deixa caber}, semanas com pedido]      regras: M60 A60 M15 A15 M5 PA PD
«Semanas» é um número: o bit w (1, 2, 4, 8…) está ligado se for a semana w da época (cada grupo é um só dia da semana).
com  hs = [[voo, A/D, dia, 'HHMM' pedida, 'HHMM' atribuída, código ('' = OK), semanas], ...]  (os slots atribuídos) e com  hm = {'A': [7 linhas], 'D': [7 linhas]}  — um mapa por sentido, uma linha por dia da semana (seg…dom) e um carácter por semana da época:
  '.' sem voo · 's' slot confirmado · 'a' slot a uma hora alternativa · '0' sem slot mas cabe nos limites · '1' sem espaço, mas cabia só com o que está no OAG · '2' sem espaço
«Só com o que está no OAG»: com o OAG detalhado, um mov com slot conta se tiver voo à venda nesse dia; sem ele,
conta pela fração da sua rota que está no OAG (estimativa). Charters, carga e posicionamentos contam sempre.
A marca de cada voo da lista é a % das datas em que pesa e está à venda.
"""
import collections, csv, datetime as dt, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from schedule import IATA2ICAO, ocs_date

TOP = 12
CAP = {'M60': 26, 'A60': 16, 'M15': 7, 'A15': 4, 'M5': 4, 'PA': 3200, 'PD': 3850}
# regra -> (minutos da janela, quem conta, o que soma)
RULES = {'M60': (60, 'AD', 'n'), 'A60': (60, 'A', 'n'), 'M15': (15, 'AD', 'n'), 'A15': (15, 'A', 'n'), 'M5': (5, 'AD', 'n'), 'PA': (60, 'A', 's'), 'PD': (60, 'D', 's')}


OGRP = {'EJU': 'U2', 'EZY': 'U2', 'EZS': 'U2', 'DS': 'U2', 'EC': 'U2', 'RK': 'FR', 'A0': 'BA', 'TSC': 'TS', 'VOE': 'V7'}
TOL = 120          # minutos entre a hora pedida no OCS e a hora à venda no OAG
TOL2 = 600         # até aqui conta como «à venda a outra hora»
E0 = dt.date(2027, 1, 1)


def oag_sold(ocs, oagf, d0, d1):
    """Devolve o conjunto {(nº da linha do OCS, data)} dos movs regulares com voo à venda no OAG."""
    off = 0 if '_LT' in os.path.basename(ocs).upper() else 60            # OAG em hora local do Porto; OCS em UTC (verão: -1 h)
    hm = lambda t: int(t[:2]) * 60 + int(t[2:])
    oag = collections.defaultdict(list)
    for r in csv.DictReader(open(oagf, encoding='utf-8-sig')):
        day = (dt.date.fromisoformat(r['Time series']) - E0).days
        dep, arr = hm(r['Local Dep Time']), hm(r['Local Arr Time'])
        if r['Dep Airport Code'] == 'OPO': ad, ap, m = 'D', r['Arr Airport Code'], day * 1440 + dep
        else: ad, ap, m = 'A', r['Dep Airport Code'], (day + (1 if arr < dep - 180 else 0)) * 1440 + arr
        oag[(OGRP.get(r['Carrier Code'], r['Carrier Code']), ap, ad)].append(m - off)
    req = collections.defaultdict(list)
    for i, r in enumerate(csv.DictReader(open(ocs, encoding='utf-8-sig'))):
        r = {k.strip(): (v or '').strip() for k, v in r.items() if k}
        sn = r.get('SERVICE NUMBER', '')
        if not sn or r.get('A/D') not in ('A', 'D') or r.get('TY OP', '')[:1] not in 'JG': continue
        c = sn[:2] if len(sn) > 2 and (sn[2] == ' ' or sn[2].isdigit()) else sn[:3]
        t = r.get('REQ TIME', ''); t = t if t.isdigit() else r.get('TIME', '')
        if not t.isdigit() or t == '9999': continue
        x = max(ocs_date(r['START DATE']), d0)
        while x <= min(ocs_date(r['END DATE']), d1):
            if str(x.isoweekday()) in r.get('FREQ', ''): req[(OGRP.get(c, c), r.get('L/N') or r.get('O/D', ''), r['A/D'])].append(((x - E0).days * 1440 + hm(t), i, x))
            x += dt.timedelta(days=1)
    import bisect
    sold = set(); other = {}         # other: há voo à venda nesse dia, mas a mais de TOL minutos da hora pedida
    for k, rs in req.items():
        os_ = sorted(oag.get(k, []));
        if not os_: continue
        ua, ub = set(), set()
        for tol, out in ((TOL, sold), (TOL2, other)):
            pairs = []
            for a, (m, i, x) in enumerate(rs):
                if a in ua: continue
                lo = bisect.bisect_left(os_, m - tol); hi = bisect.bisect_right(os_, m + tol)
                pairs += [(abs(os_[b] - m), a, b) for b in range(lo, hi) if b not in ub]
            for df, a, b in sorted(pairs):
                if a in ua or b in ub: continue
                ua.add(a); ub.add(b)
                if out is sold: sold.add((rs[a][1], rs[a][2]))
                else: other[(rs[a][1], rs[a][2])] = '%02d%02d' % divmod(os_[b] % 1440, 60)   # hora à venda (no fuso do OCS)
    return sold, other


def main(season, ocs, oagf=None):
    d = json.load(open(season))
    d0, d1 = dt.date.fromisoformat(d['from']), dt.date.fromisoformat(d['to'])
    sale = {(r['c'], r['a']): r['sale'] for r in d['r'] if r.get('sale')}
    held = collections.defaultdict(list)      # data -> [(min, voo, A/D, aeroporto, cia, peso OAG, marca, %, lugares)]
    want = collections.defaultdict(dict)      # (cia, aeroporto, A/D, dia, hora pedida) -> {data: lugares}
    rheld = collections.defaultdict(lambda: collections.defaultdict(dict))  # (cia, aeroporto) -> A/D -> {data com slot: 's' ou 'a'}
    wk0 = dt.date.fromisoformat(d['wk0']); hser = {}
    sold, other = oag_sold(ocs, oagf, d0, d1) if oagf else (None, {})
    for li, r in enumerate(csv.DictReader(open(ocs, encoding='utf-8-sig'))):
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
            f = s[0] / s[1]; k = 'J'; w = 1.0 if f >= 0.9 else f
        else: k, w = '', 1.0
        if sold is not None and ty in 'JG': k = 'J'
        m = int(t[:2]) * 60 + int(t[2:])
        if ty in 'JCG':
            ch = 's' if r.get('CLEAR CODE', '').upper() == 'OK' else 'a'
            rq = r.get('REQ TIME', ''); rq = rq if rq.isdigit() else t
            for x in days:
                hk = ((c, ap), ' '.join(sn.split()), r['A/D'], x.weekday(), rq, t, '' if ch == 's' else r.get('CLEAR CODE', '').upper())
                hser[hk] = hser.get(hk, 0) | (1 << max(0, (x - wk0).days // 7))
            for x in days:
                if ch == 'a' or x not in rheld[(c, ap)][r['A/D']]: rheld[(c, ap)][r['A/D']][x] = ch
        for x in days:
            wx = (1.0 if (li, x) in sold else 0.0) if (sold is not None and ty in 'JG') else w
            held[x].append((m, ' '.join(sn.split()), r['A/D'], ap, c, wx, k, other.get((li, x), ''), seats))
    blk = collections.defaultdict(list)
    wk0 = dt.date.fromisoformat(d['wk0']); nw = d['nw']; hmap = {}
    def cell(k, ad, x, ch):
        m = hmap.setdefault(k, {'A': [['.'] * nw for _ in range(7)], 'D': [['.'] * nw for _ in range(7)]})[ad][x.weekday()]
        w = (x - wk0).days // 7
        if 0 <= w < nw and '.sa012'.index(ch) > '.sa012'.index(m[w]): m[w] = ch
    for (c, ap, ad, wd, req), dates in want.items():
        t = int(req[:2]) * 60 + int(req[2:]) // 5 * 5; full = oagfull = 0; who = collections.Counter(); whos = collections.Counter(); why = collections.Counter()
        wm = collections.Counter(); wsm = collections.Counter(); wom = collections.Counter(); womt = collections.defaultdict(collections.Counter); dm = 0
        for x, seats in dates.items():
            hs = held.get(x, []); hit = set(); oag = False; bit = 1 << max(0, (x - wk0).days // 7); dm |= bit
            for rule, (span, dirs, what) in RULES.items():
                if ad not in dirs: continue
                add = seats if what == 's' else 1; lim = CAP[rule]; bad = False
                for s0 in range(t - span + 5, t + 1, 5):
                    inw = [h for h in hs if s0 <= h[0] < s0 + span and h[2] in dirs]
                    val = lambda h, w: (h[8] if what == 's' else 1) * (h[5] if w else 1)
                    if sum(val(h, 0) for h in inw) + add > lim:
                        bad = True; hit.update(inw)
                    if sum(val(h, 1) for h in inw) + add > lim + 1e-9: oag = True
                if bad: why[rule] |= bit
            if hit:
                full += 1
                for h in hit:
                    kk = (h[1], h[2], h[3], h[4], '%02d%02d' % divmod(h[0], 60), h[6]); who[kk] += 1; whos[kk] += h[5]
                    wm[kk] |= bit
                    if h[5] > 1 - 1e-9: wsm[kk] |= bit
                    if h[7]: wom[kk] |= bit; womt[kk][h[7]] += 1
            if oag: oagfull += 1
            cell((c, ap), ad, x, '2' if oag else '1' if hit else '0')
        def mark(kk):
            if not kk[5]: return '', 100
            pct = round(100 * whos[kk] / who[kk])
            return ('N' if whos[kk] < 1e-9 else 'Y' if (whos[kk] > who[kk] - 1e-9 if sold is not None else pct >= 90) else 'P'), pct
        rank = sorted(who.items(), key=lambda kv: ({'N': 0, 'P': 1, '': 2, 'Y': 3}[mark(kv[0])[0]], -kv[1], kv[0][4]))
        by = [[k[0], k[1], k[2], k[3], k[4], n, *mark(k), wm[k], wsm[k]] + ([wom[k], womt[k].most_common(1)[0][0]] if wom[k] else []) for k, n in rank]
        blk[(c, ap)].append([ad, wd, req, len(dates), full, oagfull, by, 0, dict(why), dm])
    for (c, ap), ads in rheld.items():
        for ad, xs in ads.items():
            for x, ch in xs.items(): cell((c, ap), ad, x, ch)
    for r in d['r']: r.pop('blk', None); r.pop('hm', None)
    done = set()
    for r in d['r']:
        k = (r['c'], r['a'])
        if k in blk and k not in done and (r.get('k') or 'J') in 'JG':
            r['blk'] = sorted(blk[k], key=lambda g: (g[1], g[0], g[2])); done.add(k)
    for r in d['r']:                                  # rotas só charter
        k = (r['c'], r['a'])
        if k in blk and k not in done:
            r['blk'] = sorted(blk[k], key=lambda g: (g[1], g[0], g[2])); done.add(k)
    hs = collections.defaultdict(list)                # slots atribuídos: [voo, A/D, dia, 'HHMM' pedida, 'HHMM' atribuída, código, semanas]
    for (k, fl, ad, wd, rq, t, cc), m in hser.items(): hs[k].append([fl, ad, wd, rq, t, cc, m])
    for r in d['r']: r.pop('hs', None)
    seen = set()
    for pref in ('JG', 'C'):                          # o mapa fica na rota regular; se só houver charter, nessa
        for r in d['r']:
            k = (r['c'], r['a'])
            if k in hmap and k not in seen and (r.get('k') or 'J') in pref:
                r['hm'] = {ad: [''.join(row) for row in rows] for ad, rows in hmap[k].items() if any(ch != '.' for row in rows for ch in row)}; seen.add(k)
                if hs.get(k): r['hs'] = sorted(hs[k], key=lambda h: (h[2], h[1], h[4]))
    d['cap'] = CAP
    if sold is not None: d.setdefault('oag', {})['detail'] = 1
    json.dump(d, sys.stdout, ensure_ascii=False, separators=(',', ':'))


if __name__ == '__main__':
    main(*sys.argv[1:4])
