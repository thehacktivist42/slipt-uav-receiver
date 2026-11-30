import matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':13,'axes.spines.top':False,'axes.spines.right':False})
GREY='#9aa3b5'; HI='#2b3a9e'; ACC='#c0392b'
def fig(names,E,Ec,O,Oc,hi,fn,title):
    f,ax=plt.subplots(1,2,figsize=(11,4.6),sharey=True)
    y=range(len(names))[::-1]
    col=[HI if n in hi else GREY for n in names]
    ax[0].barh(list(y),E,xerr=Ec,color=col,error_kw=dict(ecolor='#444',lw=1,capsize=3))
    ax[0].set_xlabel('Harvested energy (% of optimum)'); ax[0].set_xlim(0,125); ax[0].set_xticks(range(0,101,20)); ax[0].spines['bottom'].set_bounds(0,100)
    ax[1].barh(list(y),O,xerr=Oc,color=col,error_kw=dict(ecolor='#444',lw=1,capsize=3))
    ax[1].set_xlabel('Avoidable outage (%)'); ax[1].set_xlim(0,max(o+c for o,c in zip(O,Oc))*1.25)
    ax[0].set_yticks(list(y)); ax[0].set_yticklabels(names)
    for a,vals,cis in ((ax[0],E,Ec),(ax[1],O,Oc)):
        xm=a.get_xlim()[1]
        for yy,v,c in zip(y,vals,cis): a.text(min(v+c,xm*0.86)+xm*0.015,yy,f'{v:.1f}',fontsize=11,color='#222',va='center')
        a.grid(axis='x',color='#e3e3e3'); a.set_axisbelow(True)
    f.suptitle(title,fontsize=14); f.tight_layout(); f.savefig(fn); plt.close(f)
n1=['Constant split','PM$_{2.5}$ threshold','Hand-designed fuzzy','Model-based (full prec.)','16-entry LUT','LUT on 5 inputs','MLP Q-network','ANFIS','Spiking network (8-bit)']
fig(n1,[72.6,76.9,93.0,97.4,94.3,91.9,80.6,67.5,81.9],[5.0,7.9,4.0,2.2,4.7,4.4,8.0,15.3,9.8],
    [5.7,10.2,3.6,1.4,1.9,5.0,8.9,0.1,1.7],[5.8,8.8,4.0,1.4,2.1,2.3,7.3,0.1,1.4],{'16-entry LUT'},'slide_scen1.pdf','Scenario I: 22 test flights (mean, 95% CI)')
n3=['Last reading','16-entry LUT','Linear predictor','Quadratic predictor','MLP','SNN (integer)']
fig(n3,[92.97,90.31,93.21,93.01,83.56,49.09],[5.04,6.48,4.86,5.19,9.47,15.06],[9.33,9.70,8.61,8.76,3.47,1.49],[6.60,7.59,6.52,6.60,3.56,1.26],{'16-entry LUT'},'slide_scen3.pdf','Scenario III: jitter, decision applied 10 ms later')
