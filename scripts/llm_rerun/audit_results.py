import json,glob,re,sys,collections
B=sys.argv[1]; only=set(sys.argv[2].split(',')) if len(sys.argv)>2 else None
def v(x): return (x or {}).get('value')
def qs(x): q=(x or {}).get('quote'); return ' '.join(q) if isinstance(q,list) else (q or '')
letters=lambda s: re.sub(r'[^A-Z]','',s.upper())
kinds=collections.Counter(); prob=[]
for p in sorted(glob.glob(f'{B}/results/*.json')):
    pid=p.split('/')[-1][:-5]
    if only and pid not in only: continue
    d=json.load(open(p)); t=open(f'{B}/papers/{pid}.md').read()
    kinds[d['study_kind']['value']]+=1
    names=set();seqs=set()
    for a in d['assays']:
        for k in ('pcr_primer_forward','pcr_primer_reverse'):
            s=v(a[k])
            if s:
                seqs.add(s)
                for part in s.split(' | '):
                    if part not in letters(qs(a[k])): prob.append((pid,k,'sequence not in its quote',part))
        for k in ('pcr_primer_name_forward','pcr_primer_name_reverse'):
            if v(a[k]): names.add(v(a[k]).lower())
        for k in ('annealingTemp','pcr_cycles','ampliconSize'):
            n=v(a[k])
            if n:
                for num in re.findall(r'\d+(?:\.\d+)?',n):
                    if num not in qs(a[k]): prob.append((pid,k,'number not in quote',n))
    for f,x in d['fields'].items():
        if f in('neg_cont_0_1','pos_cont_0_1') and v(x)=='0': prob.append((pid,f,'coded 0',qs(x)[:200]))
    hs=re.findall(r'- (\w+): (.*)',t.split('## Abstract')[0])
    for k,val in hs:
        if k.endswith('primer_sequence'):
            for s in val.split(' | '):
                if len(s)>=15 and not any(s in x or x in s for x in seqs) and d['study_kind']['value']=='amplicon':
                    prob.append((pid,k,'hint sequence unused',s))
        if k.endswith('primer_name'):
            for s in val.split(' | '):
                if s.lower() not in names and d['study_kind']['value']=='amplicon': prob.append((pid,k,'hint name unused',s))
    if d['study_kind']['value']!='amplicon': prob.append((pid,'study_kind',d['study_kind']['value'],d['study_kind']['quote'][:160]+' || '+d.get('notes','')[:160]))
print(kinds)
for x in prob: print(' | '.join(map(str,x)))
