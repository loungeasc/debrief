#!/usr/bin/env python3
"""Junta ao resumo de uma época (JSON do schedule.py / schedule_log.py) os voos regulares à venda, do OAG.

Uso:  python3 -I tools/schedule_oag.py epoca.json oag.csv > saida.json

O CSV do OAG tem uma linha por companhia e sentido (Dep/Arr Airport Code, Frequency = voos na época).
Cada rota regular (J ou G) fica com  sale = [movs à venda no OAG, movs pedidos no OCS]  — chegadas + partidas,
somando as companhias que o OAG junta (easyJet U2/DS/EC, Ryanair FR/RK). Charters não levam marca (o OAG só tem regulares).
"""
import collections, csv, json, sys

GRP = {'DS': 'U2', 'EC': 'U2', 'RK': 'FR', 'A0': 'BA', 'CSW': 'CS'}
g = lambda c: GRP.get(c, c)


def main(season, oagf):
    d = json.load(open(season))
    oag = collections.Counter()
    for r in csv.DictReader(open(oagf, encoding='utf-8-sig')):
        ap = r['Arr Airport Code'] if r['Dep Airport Code'] == 'OPO' else r['Dep Airport Code']
        oag[(g(r['Carrier Code'].strip()), ap.strip())] += int(r['Frequency'])
    key = lambda r: (g((d['al'].get(r['c']) or ['', ''])[1] or r['c']), r.get('via') or r['a'])
    reg = [r for r in d['r'] if (r.get('k') or ('C' if r.get('ch') else 'J')) in 'JG']
    req = collections.Counter()
    for r in reg: req[key(r)] += r['t']
    for r in d['r']: r.pop('sale', None)
    for r in reg: r['sale'] = [oag.get(key(r), 0), req[key(r)]]
    d['oag'] = {'file': oagf.rsplit('/', 1)[-1], 'movs': sum(oag.values())}
    miss = sorted(k for k in oag if k not in req)
    if miss: print('no OAG e sem rota no OCS:', miss, file=sys.stderr)
    json.dump(d, sys.stdout, ensure_ascii=False, separators=(',', ':'))


if __name__ == '__main__':
    main(*sys.argv[1:3])
