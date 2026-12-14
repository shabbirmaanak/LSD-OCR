# Builds the extension copy of Kanz al-Lulu: adds whole-word ligatures so the typed words
# بهن, بهائي, بهن صاحبة, بهائيصاحب SHOW as the Kanz title shapes (the glyphs behind < > × ÷).
# Screen only: the text itself is unchanged, so receivers still get the words.
# Run: python3 scripts/kanz-titles.py   (needs fontTools + brotli)
import copy, sys
from fontTools.ttLib import TTFont
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
import os
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC=os.path.join(ROOT,'site','fonts','kanz-al-lulu.woff2')  # the untouched font
f=TTFont(SRC); cm=f.getBestCmap()
def g(c): return cm[ord(c)]
def seq(w): return ' '.join(g(c) for c in w)
letters=sorted({cm[c] for c in cm if 0x620<=c<=0x64A or 0x66E<=c<=0x6D3 or c==0x6D5 or 0x6EE<=c<=0x6FF})
titles=[('بهن صاحبة','multiply'),('بهائيصاحب','divide'),('بهائي','greater'),('بهن','less')]
fea='@L = ['+' '.join(letters)+'];\n'
for i,(w,t) in enumerate(titles):
  s=' '.join(x+"'" for x in seq(w).split())
  fea+=f"lookup T{i} {{ ignore sub @L {s}; ignore sub {s} @L; sub {s} by {t}; }} T{i};\n"
fea+='feature ccmp { script arab; '+' '.join(f'lookup T{i};' for i in range(len(titles)))+' } ccmp;\n'
tmp=TTFont(SRC); del tmp['GSUB']
addOpenTypeFeaturesFromString(tmp,fea,tables=['GSUB'])
new=tmp['GSUB'].table; orig=f['GSUB'].table
off=len(orig.LookupList.Lookup)
for lk in new.LookupList.Lookup:
  for st in lk.SubTable:
    def fix(o):
      for r in getattr(o,'SubstLookupRecord',[]) or []: r.LookupListIndex+=off
    fix(st)
    for rs in (getattr(st,'ChainSubRuleSet',None) or []):
      for r in (rs.ChainSubRule if rs else []): fix(r)
    for rs in (getattr(st,'ChainSubClassSet',None) or []):
      for r in (rs.ChainSubClassRule if rs else []): fix(r)
  orig.LookupList.Lookup.append(lk)
orig.LookupList.LookupCount=len(orig.LookupList.Lookup)
# lookups referenced by the feature (top-level, not the nested ligature ones)
nf=[fr for fr in new.FeatureList.FeatureRecord if fr.FeatureTag=='ccmp'][0]
top=[i+off for i in nf.Feature.LookupListIndex]
n=0
for fr in orig.FeatureList.FeatureRecord:
  if fr.FeatureTag=='ccmp':
    fr.Feature.LookupListIndex+=top; fr.Feature.LookupCount=len(fr.Feature.LookupListIndex); n+=1
print('lookups added',len(new.LookupList.Lookup),'top',top,'ccmp records',n, [lk.LookupType for lk in new.LookupList.Lookup])
f.flavor='woff2'; f.save(sys.argv[1] if len(sys.argv)>1 else os.path.join(ROOT,'extension','fonts','kanz-al-lulu.woff2'))
