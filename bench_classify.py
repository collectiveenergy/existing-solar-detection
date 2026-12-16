import pandas as pd, re, numpy as np
m=pd.read_csv('matches.csv')
GEN=set('HEALTH CENTER CENTERS MEDICAL COMMUNITY INC FAMILY CLINIC THE OF AT AND CARE NY LLC SERVICES SERVICE NEW YORK DC CORP CORPORATION HOSPITAL ST STREET AVE AVENUE BLVD RD WARD NYU LANGONE H+H DOHMH'.split())
def toks(s): return {t for t in re.findall(r'[A-Z]{3,}',str(s).upper()) if t not in GEN}
med=m.b_property_type.str.lower().str.contains('medical office|clinic|outpatient',na=False)
name_hit=[bool(toks(a)&toks(b)) or bool(re.search(r'HEALTH CENTER|D&TC|DTC|DIAGNOSTIC|FHC|FAMILY HEALTH|UNITY HEALTH|HEALTH HUB',str(b).upper())) for a,b in zip(m.Site_Name,m.b_name)]
m['full']=med & np.array(name_hit)
m['area_ratio']=m.floor_area_sqft_est/m.b_gfa
m['kwh_ratio']=m.annual_energy_consumption_kwh/m.b_elec_kwh
m['b_int']=m.b_elec_kwh/m.b_gfa
f=m[m.full].drop_duplicates('b_name')
pd.set_option('display.width',300,'display.max_colwidth',45,'display.max_rows',300)
print(f[['Site_Name','b_name','b_property_type','b_source','b_yr','b_gfa','floor_area_sqft_est','est_floors','tall_building','area_ratio','kwh_ratio','b_int','intensity_kwh_per_sqft']].round(2).to_string())
f.to_csv('full.csv',index=False)
