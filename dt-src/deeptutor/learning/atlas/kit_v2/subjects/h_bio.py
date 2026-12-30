"""High school biology models. Keep the public Kit v2 IDs and control contracts."""

from __future__ import annotations

from typing import Any

from ..shell import _js_str, _safe_int, _safe_str, _slider
from .h_bio_g6 import _choice, _panel, _topic_view
from .h_chem_kit_text import bilingual


@bilingual("bio_punnett_pedigree_v1")
def _build_bio_punnett_pedigree(params: dict[str, Any]) -> str:
    if comparison := _topic_view(params, "paper"):
        return comparison
    female = _safe_str(params.get("p1"), "Aa")
    male = _safe_str(params.get("p2"), "Aa")
    mother = {"XBXB": "ᴮᴮ", "XBXb": "ᴮᵇ", "XbXB": "ᴮᵇ", "XbXb": "ᵇᵇ"}.get(female, "ᴮᵇ")
    father = {"XBY": "ᴮ", "XbY": "ᵇ"}.get(male, "ᴮ")
    # Each parent contributes one of two equally likely copies of one locus.
    if (
        len(female) != 2
        or len(male) != 2
        or not (female + male).isascii()
        or not (female + male).isalpha()
        or len(set((female + male).lower())) != 1
    ):
        female = male = "Aa"
    female, male = "".join(sorted(female)), "".join(sorted(male))
    controls = _choice(
        "pun-mode",
        "单基因模型",
        [("mono", "完全显性"), ("lethal", "显性纯合致死"), ("xlinked", "伴 X 隐性")],
        params.get("mode"),
    )
    controls += _choice(
        "pun-mate",
        "独立群体例题",
        [("self", "分别自交"), ("random", "随机交配")],
        params.get("mate"),
    )
    controls += _choice(
        "pun-epi",
        "双杂合子自交的表型比",
        [
            ("none", "单基因"),
            ("9331", "9∶3∶3∶1"),
            ("97", "9∶7"),
            ("1231", "12∶3∶1"),
            ("151", "15∶1"),
        ],
        params.get("epi"),
    )
    cells = "".join(
        f"""<rect id="pun-box-{i}{j}" x="{86 + 117 * j}" y="{92 + 75 * i}" width="110" height="68" rx="9" fill="url(#pun-g-info)" stroke="var(--info)"/>
<text id="cell-{i}{j}" class="t lk-halo" x="{141 + 117 * j}" y="{120 + 75 * i}" text-anchor="middle">合子</text>
<text id="pun-p-{i}{j}" class="ts" x="{141 + 117 * j}" y="{144 + 75 * i}" text-anchor="middle">1/4</text>"""
        for i in range(2)
        for j in range(2)
    )
    svg = f"""<g data-s="1">
<text id="pun-cross" class="t" text-anchor="middle" x="171" y="34">{female} × {male}</text>
<text class="ts" x="22" y="74">雌 ↓ 雄 →</text>
<text id="pun-m0" class="th" x="141" y="74">A</text><text id="pun-m1" class="th" x="258" y="74">a</text>
<text id="pun-f0" class="th" x="49" y="131">A</text><text id="pun-f1" class="th" x="49" y="206">a</text>
{cells}</g>
<g data-s="2">
<rect x="338" y="14" width="286" height="222" rx="11" fill="url(#pun-g-ok)" stroke="var(--border)"/>
<text class="th" x="481" y="43">另例 · 混合群体</text>
<text class="ts" x="481" y="76" text-anchor="middle">AA 占 1/3，Aa 占 2/3</text>
<text class="ts" x="481" y="102" text-anchor="middle">各亲本等量繁殖，均无致死</text>
<rect x="364" y="124" width="234" height="18" rx="4" fill="var(--border)"/>
<rect id="pun-aa" x="364" y="124" width="39" height="18" rx="4" fill="var(--ok)"/>
<text class="th" id="pun-aa-txt" x="481" y="174">自交后 aa 占 1/6</text>
<text class="ts" id="pun-calc" x="481" y="206" text-anchor="middle">2/3 × 1/4</text></g>
<g data-s="3">
<rect x="17" y="255" width="607" height="86" rx="10" fill="url(#pun-g-acc)" stroke="var(--border)"/>
<text id="pun-head" class="th lk-halo" x="320" y="284">完全显性时的表型</text>
<text id="pun-result" class="t" text-anchor="middle" x="320" y="318">按格数统计</text></g>"""
    script = (
        f"""  const f={_js_str(female)},m={_js_str(male)},xf={_js_str(mother)},xm={_js_str(father)};
"""
        + """
  function prob(a,b){
    if(!b)return '无存活后代';
    let x=a,y=b;
    while(y){const rem=x%y; x=y; y=rem;}
    return b===x?String(a/x):a/x+'/'+b/x;
  }
  function draw(){
    const mode=value('pun-mode'), x=mode==='xlinked', lethal=mode==='lethal';
    const F=x?['X'+xf[0],'X'+xf[1]]:[f[0],f[1]], M=x?['X'+xm,'Y']:[m[0],m[1]];
    const dom=f[0].toUpperCase(), cross=F.join('')+'×'+M.join('');
    text('pun-cross',cross); text('pun-parents',cross);
    const counts=new Map();
    let live=0, recessive=0, sons=0;
    for(let i=0;i<2;i++){
      text('pun-f'+i,F[i]); text('pun-m'+i,M[i]);
      for(let j=0;j<2;j++){
        const key=String(i)+j, gt=x?F[i]+M[j]:[F[i],M[j]].sort().join('');
        const died=lethal&&gt===dom+dom, affected=x?!gt.includes('ᴮ'):!gt.includes(dom);
        if(!died){
          live++; counts.set(gt,(counts.get(gt)||0)+1);
          if(affected){recessive++; if(x&&j===1)sons++;}
        }
        text('cell-'+key,gt); text('pun-p-'+key,died?'1/4 · 致死':x&&affected?'1/4 · 患病':'1/4');
        attr('pun-box-'+key,'fill','url(#pun-g-'+(died?'risk':affected?'ok':'info')+')');
      }
    }
    const ratio=Array.from(counts).map(pair=>pair[0]+' '+prob(pair[1],live)).join('，');
    text('pun-ratio',x?'患病 '+prob(recessive,4)+'，男孩中患病 '+prob(sons,2):
      live?(lethal?'存活者中 ':'合子中 ')+ratio:'无存活后代，无法求条件比例');
    text('pun-survival',x?'患病男孩占全部 '+prob(sons,4):'存活比例 '+prob(live,4));
    const self=value('pun-mate')==='self';
    attr('pun-aa','width',234/(self?6:9));
    text('pun-aa-txt',self?'自交后 aa 占 1/6':'随机交配后 aa 占 1/9');
    text('pun-calc',self?'只有 Aa 贡献，2/3 × 1/4':'雌雄配子各有 1/3 为 a');
    const pairs={
      '9331':['9∶3∶3∶1','1∶1∶1∶1','四类各自表现一种表型。'],
      '97':['9∶7','1∶3','后三类表现为同一种表型。'],
      '1231':['12∶3∶1','2∶1∶1','前两类表现为同一种表型。'],
      '151':['15∶1','3∶1','前三类表现为同一种表型。']
    }[value('pun-epi')];
    text('pun-head',pairs?'另例 · AaBb 自交与测交':x?'伴 X 隐性 · 分母随条件改变':lethal?'按子代存活情况重新统计':'完全显性 · 同表型合并');
    text('pun-result',pairs?'自交 '+pairs[0]+' → 测交 '+pairs[1]:
      x?'患病男孩 '+sons+' 格，男孩 2 格，全部 4 格':live?'显性 '+prob(live-recessive,live)+'，隐性 '+prob(recessive,live):'存活者分母为零');
    text('pun-why',pairs?'双基因例题假设独立遗传、无致死，按 A–B–、A–bb、aaB–、aabb 的次序合并。'+pairs[2]+'测交亲本为 AaBb 与 aabb。':
      x?'母方提供行配子，父方提供列配子。每格占全部受精组合的四分之一。仅在男孩中统计时，保留含 Y 的一列。':
      lethal?'以受精时的四格为起点，扣除显性纯合子。若指定的亲本自身属于致死基因型，这只是给定配子比例的假想组合，不能作为自然亲本。':
      '每个格子代表一个等可能的配子组合。纯合子产生的两份同类配子仍各占一格的行或列权重。');
  }
  bind(['pun-mode','pun-mate','pun-epi'],[],'pun-reset',draw);
"""
    )
    return _panel(
        "pun",
        "paper",
        "用棋盘格核对遗传概率",
        "左图为单基因组合，右图另给群体组成，下方可独立比较双基因表型比。",
        controls,
        [
            ("pun-parents", f"{female}×{male}"),
            ("pun-ratio", "组合比例"),
            ("pun-survival", "存活比例"),
        ],
        svg,
        "按雌雄配子相遇的组合计数，区分合子总体与给定条件下的子集。",
        (
            "模型假定分离正常、随机受精，未指定的基因型具有相同存活机会。",
            "自交先在每种亲本内算子代比例再加权。随机交配先分别求雌雄配子频率再相乘。",
            "灰色条代表群体全部子代，色块代表 aa 子代。双基因例题需先确定各基因型与表型的对应关系。",
        ),
        script,
        height=360,
        detail='<p id="pun-why" aria-live="polite"></p>',
    )


@bilingual("bio_photo_resp_v1")
def _build_bio_photo_resp(params: dict[str, Any]) -> str:
    if comparison := _topic_view(params, "instrument"):
        return comparison
    light = _safe_int(params.get("light"), 60, 0, 100)
    resp = _safe_int(params.get("resp"), 4, 0, 50)
    controls = _choice(
        "pr-perturb",
        "条件",
        [
            ("normal", "对照"),
            ("co2_up", "CO₂ 增加"),
            ("mg_def", "长期缺镁"),
            ("light_off", "突然遮光"),
            ("co2_off", "停止固定 CO₂"),
        ],
        params.get("perturb"),
    )
    controls += _slider("pr-light", "设定光强", "pr-lv", str(light), 0, 100, light, "相对光照强度")
    controls += _slider("pr-resp", "呼吸速率", "pr-rv", str(resp), 0, 50, resp, "呼吸速率")
    svg = """<g data-s="1">
<text class="ts" x="20" y="25">速率</text>
<path stroke="var(--accent)" stroke-width="3" d="M110 20 H138"/>
<text class="ts" x="150" y="25">总光合</text>
<path stroke="var(--info)" stroke-width="3" d="M250 20 H278"/>
<text class="ts" x="290" y="25">净光合</text>
<circle cx="458" cy="20" r="5" fill="var(--ok)"/>
<text class="ts" x="474" y="25">光补偿点</text>
<path d="M60 44 V255 M60 150 H605" fill="none" stroke="var(--text-2)" stroke-width="1.5"/>
<path d="M60 50 H600 M60 250 H600" fill="none" stroke="var(--border)" stroke-dasharray="5 5"/>
<text class="ts" x="47" y="54" text-anchor="end">50</text>
<text class="ts" x="47" y="154" text-anchor="end">0</text>
<text class="ts" x="47" y="254" text-anchor="end">−50</text>
<text class="ts" x="60" y="272">0</text>
<text class="ts" x="604" y="272" text-anchor="end">100</text>
<text class="th" x="330" y="272">实际光强</text>
</g><g data-s="2">
<polyline id="pr-p" points="60,150 70,147" fill="none" stroke="var(--accent)" stroke-width="2.6"/>
<polyline id="pr-n" points="60,158 70,155" fill="none" stroke="var(--info)" stroke-width="2.6"/>
<path id="pr-line" d="M384 45 V250" stroke="var(--border-bright)" stroke-dasharray="5 5"/>
<circle id="pr-dot-p" r="5" cx="60" cy="150" fill="var(--accent)"/>
<circle id="pr-dot-n" r="5" cx="60" cy="158" fill="var(--info)"/>
<circle id="pr-comp" r="6" cx="90" cy="150" stroke="var(--surface)" stroke-width="1.5" fill="var(--ok)"/>
</g><g data-s="3">
<rect x="24" y="289" width="592" height="73" rx="10" fill="url(#pr-g-ok)" stroke="var(--border)"/>
<text class="th lk-halo" id="pr-state" x="320" y="317">三碳、五碳化合物的短时变化</text>
<text class="ts" id="pr-power" x="320" y="344" text-anchor="middle">光反应提供 ATP 和 NADPH</text></g>"""
    script = """
  function draw(){
    const light=Number(value('pr-light')), R=Number(value('pr-resp')), mode=value('pr-perturb');
    const dark=mode==='light_off', fixed=mode==='co2_off', incident=dark?0:light;
    const cap=fixed?0:mode==='co2_up'?50:mode==='mg_def'?23:38;
    const P=x=>cap*x/(x+25), X=x=>60+5.4*x, Y=y=>150-2*y, gross=P(incident);
    const G=[],N=[];
    for(let x=0;x<=100;x++){
      G.push(X(x)+','+Y(P(x))); N.push(X(x)+','+Y(P(x)-R));
    }
    attr('pr-p','points',G.join(' ')); attr('pr-n','points',N.join(' '));
    attr('pr-line','d','M'+X(incident)+' 46 V250');
    for(const k of ['p','n']){
      attr('pr-dot-'+k,'cx',X(incident)); attr('pr-dot-'+k,'cy',Y(gross-(k==='n'?R:0)));
    }
    const hasPoint=cap>0&&P(100)>=R, comp=hasPoint?25*R/(cap-R):0;
    show('pr-comp',hasPoint); attr('pr-comp','cx',X(comp));
    text('pr-lv',light); text('pr-rv',R);
    text('pr-gross','总光合 '+gross.toFixed(2)); text('pr-net','净光合 '+(gross-R).toFixed(2));
    text('pr-actual','实际光强 '+incident);
    text('pr-cp',hasPoint?'光补偿点 '+comp.toFixed(1):!cap&&!R?'净值全程为零':'图内无补偿点');
    const shift=light===0?['原本无光，不能套用光照下的突变结论','无光时光反应停止']:
      dark?['遮光初期 · C₃ 增加，C₅ 减少','ATP 和 NADPH 减少']:
      fixed?['固定受阻初期 · C₃ 减少，C₅ 增加','ATP 和 NADPH 消耗减慢，含量上升']:
      mode==='co2_up'?['固定加快初期 · C₃ 增加，C₅ 减少','随后还原加快，ATP 和 NADPH 消耗增加']:
      mode==='mg_def'?['长期缺镁可使叶绿素含量减少','模型只表示光合能力下降']:
      ['固定 CO₂ 消耗 C₅，产生 C₃','还原 C₃ 需要 ATP 和 NADPH'];
    text('pr-state',shift[0]); text('pr-power',shift[1]);
    text('pr-why',dark?'遮光把当前读数移到光强零处，两条曲线仍显示各光强下的参照值。短时间内，原有 C₅ 仍能参与固定，C₃ 的还原已减慢。':
      fixed?'这里假定可供固定的 CO₂ 耗尽，不把呼吸产生的 CO₂ 再固定。下方短时变化以原先有光且固定正常为前提。':
      mode==='co2_up'?'设原来 CO₂ 供应限制光合速率，增加 CO₂ 会加快固定。短时变化只说明不同反应的先后响应。':
      '气体交换按同一叶面积和时间计算。净值为正表示净吸收 CO₂，为负表示净释放 CO₂。');
  }
  bind(['pr-perturb'],['pr-light','pr-resp'],'pr-reset',draw);
"""
    return _panel(
        "pr",
        "instrument",
        "光照与叶片的二氧化碳收支",
        "上图比较稳态速率，下框分析条件改变后的短时趋势。",
        controls,
        [
            ("pr-actual", "实际光强"),
            ("pr-gross", "总光合"),
            ("pr-net", "净光合"),
            ("pr-cp", "光补偿点"),
        ],
        svg,
        "单位一致时，总光合速率等于净光合速率加呼吸速率。模型使用相对单位，假定呼吸速率不随光强改变。",
        (
            "光反应发生在类囊体薄膜上，产生 ATP 和 NADPH，释放的氧气来自水。",
            "叶绿体基质中进行的暗反应依赖光反应产物，遮光后的短暂变化不能外推到长期黑暗。",
            "净光合速率曲线与横轴相交处对应光补偿点。呼吸过强时，所示光照范围内可能没有交点。",
        ),
        script,
        detail='<p id="pr-why" aria-live="polite"></p>',
    )


@bilingual("bio_action_potential_v1")
def _build_bio_action_potential(params: dict[str, Any]) -> str:
    if comparison := _topic_view(params, "instrument"):
        return comparison
    controls = _choice(
        "ap-galv",
        "两电极与刺激点",
        [
            ("axon_mid", "同轴中点"),
            ("axon_off", "同轴偏心"),
            ("syn_pre", "刺激突触前侧"),
            ("syn_post", "刺激突触后侧"),
        ],
        params.get("galv_pos"),
    )
    for key, val_id, label, default, lo, hi, unit in [
        ("stim", "sv", "刺激强度", 55, 10, 90, ""),
        ("na", "nv", "胞外 Na⁺", 140, 60, 200, " mM"),
        ("k", "kv", "胞外 K⁺", 4, 2, 12, " mM"),
    ]:
        v = _safe_int(params.get(key if key == "stim" else key + "_ext"), default, lo, hi)
        controls += _slider("ap-" + key, label, "ap-" + val_id, str(v) + unit, lo, hi, v, label)
    svg = """<g data-s="1">
<text class="t" x="24" y="29">远处的膜电位（mV）</text>
<text class="ts" x="609" y="29" text-anchor="end">膜内电位减膜外电位</text>
<path d="M60 43 V220 H600" fill="none" stroke="var(--text-2)" stroke-width="1.5"/>
<path d="M60 108 H600" stroke="var(--border-bright)" stroke-dasharray="5 4"/>
<text class="ts" x="47" y="112" text-anchor="end">0</text>
<text class="ts" x="47" y="62" text-anchor="end">50</text>
<text class="ts" x="47" y="212" text-anchor="end">−100</text>
<text class="ts" x="602" y="239" text-anchor="end">时间 →</text>
<path id="ap-trace" d="M60 178 H600" fill="none" stroke="var(--accent)" stroke-width="3"/>
</g><g data-s="2">
<rect x="26" y="252" width="588" height="108" rx="11" fill="url(#ap-g-info)" stroke="var(--border)"/>
<path id="ap-axon" d="M58 300 H582" stroke="var(--info)" stroke-width="8" stroke-linecap="round"/>
<path id="ap-syn" d="M300 279 L318 300 L300 321 Z M337 279 V321" fill="var(--info)" stroke="var(--info)" stroke-width="3"/>
<path d="M140 278 V312 M500 278 V312" stroke="var(--text-2)" stroke-width="2" fill="none"/>
<text class="ts" x="125" y="274">电极甲</text><text class="ts" x="483" y="274">电极乙</text>
<circle id="ap-stimulus" cx="320" cy="300" r="8" fill="var(--risk)" stroke="var(--surface)" stroke-width="2"/>
<text id="ap-site" class="th" x="320" y="278">刺激</text></g>
<g data-s="3"><text class="th lk-halo" id="ap-out" x="320" y="345">比较两处兴奋的到达时刻</text></g>"""
    script = """
  function draw(){
    const stim=Number(value('ap-stim')), na=Number(value('ap-na')), k=Number(value('ap-k'));
    const where=value('ap-galv'), fired=stim>=45, syn=where.startsWith('syn');
    const rest=-70+18*Math.log(k/4), peak=30+17*Math.log(na/140);
    const Y=v=>108-v, y=Y(rest), p=Y(peak);
    const d='M60 '+y+(fired?' H143 C180 '+y+' 180 '+p+' 217 '+p+
      ' C265 '+p+' 260 '+(y+9)+' 355 '+(y+9)+' S406 '+y+' 468 '+y:'')+' H600';
    attr('ap-trace','d',d);
    const [pos,n,why]={
      axon_mid:[320,0,'同一离体神经纤维上，刺激点到两电极等距。两处同时兴奋，膜外电位相等，电表不偏转。'],
      axon_off:[218,2,'同一离体神经纤维上，兴奋从刺激处双向传导。两电极先后记录到电位变化，电表向相反方向各偏转一次。'],
      syn_pre:[221,2,'兴奋先到电极甲，再经过兴奋性化学突触使后一个神经元达到阈值，随后到达电极乙。'],
      syn_post:[424,1,'直接刺激突触后神经元，兴奋能到达电极乙。典型化学突触不能反向传递，电极甲处没有这次兴奋。']
    }[where];
    show('ap-syn',syn); attr('ap-axon','d',syn?'M58 300 H306 M343 300 H582':'M58 300 H582');
    attr('ap-stimulus','cx',pos); attr('ap-site','x',pos);
    text('ap-sv',stim); text('ap-nv',na+' mM'); text('ap-kv',k+' mM');
    text('ap-rest','静息 '+rest.toFixed(1)+' mV');
    text('ap-peak',fired?'峰值 '+peak.toFixed(1)+' mV':'未产生动作电位');
    text('ap-count','偏转 '+(fired?n:0)+' 次');
    text('ap-out',fired?(n===0?'两处同时兴奋，电位差为零':n===2?'两处先后兴奋，偏转方向相反':'仅电极乙处兴奋'):'阈下刺激未引发传播的动作电位');
    text('ap-why',fired?why:'阈下刺激可引起局部电位变化。图中两电极均远离刺激点，只记录传播到达的兴奋。');
  }
  bind(['ap-galv'],['ap-stim','ap-na','ap-k'],'ap-reset',draw);
"""
    return _panel(
        "ap",
        "instrument",
        "单根神经纤维的动作电位与电表偏转",
        "上图显示刺激所在神经元远处的跨膜电位，下图比较两处膜外电位。",
        controls,
        [("ap-rest", "静息电位"), ("ap-peak", "动作电位"), ("ap-count", "偏转次数")],
        svg,
        "红点表示刺激位置。示意模型固定阈值为 45，忽略刺激伪迹，假设兴奋传导速度相同且可分辨两次先后到达。",
        (
            "静息电位主要与 K⁺ 经通道外流有关。动作电位上升以 Na⁺ 经通道内流为主，复极化主要依靠 K⁺ 外流。两类通道运输都属于协助扩散。",
            "同一纤维在相同离子条件下，阈上刺激增强不使单次动作电位峰值继续升高。曲线仅示意外液浓度的影响。",
            "典型化学突触中，突触前膜释放递质，突触后膜上的特异性受体与之结合。信息经历电信号、化学信号、电信号的转换。",
        ),
        script,
        detail='<p id="ap-why" aria-live="polite"></p>',
    )


@bilingual("bio_cell_division_sync_v1")
def _build_bio_cell_division_sync(params: dict[str, Any]) -> str:
    if comparison := _topic_view(params, "instrument"):
        return comparison
    stage = _safe_int(params.get("stage"), 4, 0, 8)
    controls = _choice(
        "cd-type",
        "分裂类型",
        [("meiosis", "减数分裂"), ("mitosis", "有丝分裂")],
        params.get("div_type"),
    )
    controls += _slider("cd-stage", "时期", "cd-sv", str(stage + 1), 0, 8, stage, "时期序号")
    chromosomes = "".join(
        f'<path id="cd-ch{i}" d="M0 0" stroke-width="4" stroke-linecap="round" stroke="var(--accent)" fill="none"/>'
        for i in range(8)
    )
    axes = "".join(
        f"""<g>
<text class="ts" x="301" y="{82 + 86 * i}" style="text-anchor:end">{name}</text>
<path d="M308 {y - 56} V{y} H606" fill="none" stroke="var(--border-bright)"/>
<path d="M308 {y - 28} H606" stroke="var(--border)" stroke-dasharray="4 3"/>
<text class="ts" x="296" y="{y - 50}">8</text><text class="ts" x="296" y="{y + 3}">0</text>
<polyline id="cd-l-{key}" points="308,{y} 330,{y}" fill="none" stroke="var(--{color})" stroke-width="2.5"/>
<circle id="cd-dot-{i}" cx="308" cy="{y}" r="5" fill="var(--{color})" stroke="var(--surface)" stroke-width="1.2"/>
</g>"""
        for i, (name, key, color, y) in enumerate(
            [
                ("染色体", "chr", "info", 103),
                ("核 DNA", "dna", "accent", 189),
                ("单体", "sister", "ok", 275),
            ]
        )
    )
    ticks = "".join(
        f'<text x="{312 + i * 36}" y="294" class="ts" text-anchor="middle">{i + 1}</text>'
        for i in range(9)
    )
    svg = (
        """<g data-s="1">
<text id="cd-stage-svg" class="t" x="119" y="31" text-anchor="middle">分裂时期</text>
<ellipse cx="119" cy="161" rx="101" ry="113" fill="url(#cd-g-info)" stroke="var(--info)"/>
<path id="cd-mid" d="M119 54 V268" stroke="var(--border-bright)" stroke-dasharray="5 4"/>
"""
        + chromosomes
        + """<text x="119" y="294" class="ts" text-anchor="middle">单个细胞 · 计数示意</text>
</g><g data-s="2">
<text class="th" x="453" y="26">按时期比较每个细胞中的数量</text>
<path id="cd-cur" d="M456 38 V280" stroke="var(--risk)" stroke-width="1.5" stroke-dasharray="3 4"/>
"""
        + axes
        + ticks
        + """</g><g data-s="3">
<rect x="24" y="312" width="592" height="48" rx="8" stroke="var(--border)" fill="url(#cd-g-ok)"/>
<text id="cd-behav" class="th lk-halo" x="320" y="341">观察着丝粒与同源染色体</text></g>"""
    )
    script = """
  const first=[['G₁ 期','DNA 尚未复制',4,4],['S 期结束','核 DNA 倍增，染色体数不变',4,8]];
  const meiosis=first.concat([
    ['减Ⅰ前期','同源染色体联会，出现四分体',4,8],
    ['减Ⅰ中期','同源染色体分列赤道板两侧',4,8],
    ['减Ⅰ后期','同源染色体分离，着丝粒未分裂',4,8],
    ['减Ⅰ分裂完成','每个次级精母细胞有两条染色体',2,4],
    ['减Ⅱ中期','着丝粒排列在赤道板上',2,4],
    ['减Ⅱ后期','着丝粒分裂，姐妹染色单体分开',4,4],
    ['减Ⅱ分裂完成','每个精细胞只有一个染色体组',2,2]
  ]);
  const mitosis=first.concat([
    ['前期','染色质凝缩形成染色体',4,8],
    ['中期','着丝粒排列在赤道板上',4,8],
    ['后期开始','着丝粒分裂，染色体数暂时加倍',8,8],
    ['后期向两极移动','两组子染色体分别向两极移动',8,8],
    ['胞质分裂完成','每个子细胞获得完整的两组染色体',4,4],
    ['子细胞 G₁ 早期','染色质舒展，细胞开始生长',4,4],
    ['子细胞 G₁ 晚期','下一轮复制尚未开始',4,4]
  ]);
  function counts(row){
    const c=row[2],d=row[3];
    return [c,d,d===c?0:d];
  }
  function draw(){
    const tv=value('cd-type'),idx=Number(value('cd-stage')), mei=tv==='meiosis';
    const stages=mei?meiosis:mitosis, row=stages[idx], [chr,dna,sis]=counts(row);
    const separating=tv==='meiosis'?(idx===4||idx===7):(idx===4||idx===5);
    const paired=mei&&(idx===2||idx===3), haploid=mei&&idx>=5;
    show('cd-mid',separating||paired||idx===3||(mei&&idx===6));
    for(let i=0;i<8;i++){
      const id='cd-ch'+i;
      show(id,i<chr);
      if(i>=chr){attr(id,'d','M0 0'); attr(id,'stroke','var(--accent)'); continue;}
      const split=separating||paired, cols=split?2:1, rows=chr/cols;
      const j=i%rows, side=Math.floor(i/rows);
      const x=119+(split?(side?1:-1)*(paired?14:!mei&&idx===4?24:47):0);
      const y=161+(j-(rows-1)/2)*(rows>2?45:74);
      const long=j%2===0, len=long?16:10;
      const copy=haploid?0:mei&&split?side:Math.floor(j/2);
      attr(id,'stroke',(copy+j)%2?'var(--risk)':'var(--info)');
      attr(id,'d',sis?'M'+(x-7)+' '+(y-len)+' l14 '+(2*len)+' M'+(x+7)+' '+(y-len)+' l-14 '+(2*len):
        'M'+x+' '+(y-len)+' v'+(2*len));
    }
    const X=i=>312+36*i;
    ['chr','dna','sister'].forEach(function(key,j){
      const Y=r=>103+86*j-7*counts(r)[j];
      attr('cd-l-'+key,'points',stages.map((r,i)=>X(i)+','+Y(r)).join(' '));
      attr('cd-dot-'+j,'cx',X(idx)); attr('cd-dot-'+j,'cy',Y(row));
    });
    attr('cd-cur','d','M'+X(idx)+' 38 V280');
    text('cd-sv',(idx+1)+' / 9'); text('cd-stage-svg',row[0]); text('cd-behav',row[1]);
    text('cd-k-st',row[0]); text('cd-k-cnt','染色体 '+chr+' · 核 DNA '+dna+' · 染色单体 '+sis);
    text('cd-k-per','每条染色体含 '+dna/chr+' 个 DNA 分子');
    text('cd-explain',mei&&idx===4?'每一对同源染色体各有一条移向一极。不同对的非同源染色体可自由组合。本图只画一种组合。':
      separating?'着丝粒分裂后，每条原来的染色单体成为一条独立的染色体。细胞尚未一分为二，统计两极之和。':
      '纵轴按一个完整细胞计数。细胞分开后只跟踪其中一个子细胞，横轴各点的间隔不代表实际时长。');
  }
  bind(['cd-type'],['cd-stage'],'cd-reset',draw);
"""
    return _panel(
        "cd",
        "instrument",
        "细胞分裂的三项计数",
        "以体细胞 2n = 4 的二倍体动物为例，比较精子形成过程和有丝分裂。",
        controls,
        [("cd-k-st", "时期"), ("cd-k-cnt", "计数"), ("cd-k-per", "每条染色体的 DNA 数")],
        svg,
        "左图用长短标记不同的同源对，颜色区分亲本来源。交叉形表示两条姐妹染色单体，直线表示一条未复制或已经分开的染色体。",
        (
            "图形是计数符号，间期真实形态为染色质。模型忽略互换，只统计染色体上的 DNA。",
            "减数第一次分裂中同源染色体分离，两次分裂之间不再进行核 DNA 复制。",
            "有丝分裂后期和减数第二次分裂后期，姐妹染色单体分开，染色单体数按高中计数约定记为零。",
        ),
        script,
        detail='<p id="cd-explain" aria-live="polite"></p>',
    )


@bilingual("bio_dna_pcr_sim_v1")
def _build_bio_dna_pcr_sim(params: dict[str, Any]) -> str:
    if comparison := _topic_view(params, "blueprint"):
        return comparison
    cycles = _safe_int(params.get("cycles"), 3, 1, 5)
    m = _safe_int(params.get("base_m"), 100, 50, 300)
    controls = _choice(
        "dp-mode", "计数模型", [("pcr", "理想 PCR"), ("dna_rep", "半保留复制")], params.get("mode")
    )
    controls += _slider("dp-cycles", "轮数", "dp-nv", str(cycles), 1, 5, cycles, "复制轮数")
    controls += (
        '<div id="dp-extra">'
        + _slider("dp-m", "亲代双链内 A 的个数", "dp-mv", str(m), 50, 300, m, "亲代双链内腺嘌呤数")
        + "</div>"
    )
    units = "".join(
        f"""<g id="dp-unit-{i}">
<path id="dp-u-{i}" stroke-width="3.5" stroke-linecap="round" d="M{49 + i % 8 * 70} {89 + i // 8 * 38} h47" stroke="var(--info)"/>
<path id="dp-v-{i}" stroke-width="3.5" stroke-linecap="round" d="M{49 + i % 8 * 70} {97 + i // 8 * 38} h47" stroke="var(--info)"/></g>"""
        for i in range(32)
    )
    svg = (
        """<g data-s="1">
<text class="th" id="dp-title" x="320" y="30">一份双链起始</text>
<path d="M46 57 H79" stroke="var(--accent)" stroke-width="4"/>
<text class="ts" id="dp-legend1" x="92" y="61">含原链</text>
<path d="M346 57 H379" stroke="var(--info)" stroke-width="4"/>
<text class="ts" id="dp-legend2" x="392" y="61">新合成</text>
</g><g data-s="2">"""
        + units
        + """</g>
<g data-s="3">
<rect x="33" y="237" width="574" height="97" rx="11" fill="url(#dp-g-acc)" stroke="var(--border)"/>
<text class="th" id="dp-group" x="320" y="262">分子分类</text>
<rect x="80" y="278" width="480" height="12" rx="3" fill="var(--info)"/>
<rect id="dp-share" x="80" y="278" width="120" height="12" rx="3" fill="var(--accent)"/>
<text class="ts" id="dp-strands" x="320" y="317" text-anchor="middle">以单链为单位</text></g>"""
    )
    script = """
  function draw(){
    const n=Number(value('dp-cycles')),m=Number(value('dp-m')),pcr=value('dp-mode')==='pcr';
    const total=Math.pow(2,n), other=pcr?2*n:2;
    text('dp-nv',n); text('dp-mv',m); show('dp-extra',!pcr);
    text('dp-title','第 '+n+' 轮结束 · '+total+' 个双链分子');
    text('dp-legend1',pcr?'非目标长度双链':'亲代重链');
    text('dp-legend2',pcr?'目标长度双链':'新合成的轻链');
    for(let i=0;i<32;i++){
      show('dp-unit-'+i,i<total);
      attr('dp-u-'+i,'stroke',i<other?'var(--accent)':'var(--info)');
      attr('dp-v-'+i,'stroke',pcr&&i<other?'var(--accent)':'var(--info)');
    }
    attr('dp-share','width',480*other/total);
    text('dp-group',pcr?'非目标长度 '+other+' · 目标长度 '+(total-other):
      '中带 '+other+' · 轻带 '+(total-other)+' · 重带 0');
    text('dp-strands',pcr?'本轮新增单链 '+total+' · 累计新增 '+2*(total-1):'亲代链 2 条 · 全部单链 '+(2*total)+' 条');
    text('dp-total','双链总数 '+total);
    text('dp-class',pcr?'目标长度双链 '+(total-other):'含亲代链的分子占 '+(total===2?'1':'1/'+(total/2)));
    text('dp-sum',pcr?'累计引物 '+2*(total-1)+' 条':'亲代链占 1/'+total);
    text('dp-explain',pcr?'一条长于目标区段的双链为起点，目标区段两侧均有额外序列。理想倍增下，前两轮没有两端都达到目标长度的双链，第三轮才出现两个。':
      '一个双链的两条链均以氮15标记，在仅有氮14的原料条件下复制。每个双链中 A 和 T 各为 '+m+' 个，累计新增含 A 的脱氧核苷酸 '+m*(total-1)+' 个。');
  }
  bind(['dp-mode'],['dp-cycles','dp-m'],'dp-reset',draw);
"""
    return _panel(
        "dp",
        "blueprint",
        "半保留复制与理想倍增",
        "每对短线表示一个双链分子。长度为示意，色条按双链分子数统计。",
        controls,
        [("dp-total", "双链总数"), ("dp-class", "分子分类"), ("dp-sum", "单链计数")],
        svg,
        "切换模型时注意颜色的含义。半保留复制按单链来源着色，理想 PCR 按双链是否符合目标长度着色。",
        (
            "半保留复制时，亲代的两条链分别进入两个子代双链。完整分子的密度带与解链后单链的密度带不同。",
            "理想 PCR 每轮的双链数是上一轮的两倍。含一条超出目标范围的链的双链数为轮数的两倍。",
            "在此理想模型中，每条新链计一条引物。累计新链数可用最后的总链数减去最初的两条链。",
        ),
        script,
        height=352,
        detail='<p id="dp-explain" aria-live="polite"></p>',
    )


@bilingual("bio_homeostasis_loop_v1")
def _build_bio_homeostasis_loop(params: dict[str, Any]) -> str:
    if comparison := _topic_view(params, "paper"):
        return comparison
    controls = _choice(
        "hs-tab",
        "调节对象",
        [("thyroid", "甲状腺激素"), ("glucose", "血糖"), ("water_salt", "水平衡")],
        params.get("tab"),
    )
    controls += _choice(
        "hs-perturb",
        "比较的情境",
        [
            ("normal", "正常"),
            ("no_pituitary", "垂体功能缺失"),
            ("no_iodine", "长期缺碘"),
            ("excess_th", "外源甲状腺激素过多"),
            ("high_sugar", "餐后血糖升高"),
            ("dehydrate", "失水多于失盐"),
        ],
        params.get("perturb"),
    )
    nodes = "".join(
        f"""<g>
<rect id="hs-box-{i}" x="{x - 87}" y="98" width="174" height="122" rx="13" fill="url(#hs-g-info)" stroke="var(--info)"/>
<text id="hs-site-{i}" class="t" x="{x}" y="139" text-anchor="middle">调节环节</text>
<text id="hs-msg-{i}" class="th lk-halo" x="{x}" y="172">信号</text>
<text id="hs-res-{i}" class="ts" x="{x}" y="201" text-anchor="middle">变化</text></g>"""
        for i, x in enumerate((109, 320, 531))
    )
    svg = (
        """<g data-s="1">
<path id="hs-up" d="M198 158 H230" marker-end="url(#hs-ah-acc)" stroke="var(--accent)" stroke-width="2.5"/>
<path id="hs-down" d="M409 158 H441" marker-end="url(#hs-ah-acc)" stroke="var(--accent)" stroke-width="2.5"/>
"""
        + nodes
        + """</g><g data-s="2">
<path id="hs-feedback" d="M531 96 V58 H109 V95" fill="none" stroke="var(--ok)" stroke-width="2.2" marker-end="url(#hs-ah-ok)"/>
<path id="hs-second" d="M320 58 V95" stroke="var(--ok)" stroke-width="2.2" marker-end="url(#hs-ah-ok)"/>
<text id="hs-feedback-label" x="320" y="36" class="th lk-halo">负反馈</text></g>
<g data-s="3"><rect x="22" y="249" width="596" height="68" rx="10" fill="url(#hs-g-ok)" stroke="var(--border)"/>
<text class="t" x="320" y="278" text-anchor="middle" id="hs-first">分级调节</text>
<text class="ts" x="320" y="302" text-anchor="middle" id="hs-last">反馈调节</text></g>"""
    )
    script = """
  const owner={no_pituitary:'thyroid',no_iodine:'thyroid',excess_th:'thyroid',high_sugar:'glucose',dehydrate:'water_salt'};
  function draw(source){
    let tab=value('hs-tab'),p=value('hs-perturb');
    if(owner[p]&&owner[p]!==tab){
      if(source==='hs-tab'){p='normal';select('hs-perturb',p);}
      else {tab=owner[p];select('hs-tab',tab);}
    }
    const pit=p==='no_pituitary', axis=tab==='thyroid';
    let rows,note,feedback,result;
    if(axis){
      const changes={
        normal:['相对稳定','相对稳定','相对稳定','共同维持激素水平'],
        no_pituitary:['增加','缺失','降低','垂体不能分泌促甲状腺激素'],
        no_iodine:['增加','增加','降低','严重缺碘限制甲状腺激素合成'],
        excess_th:['减少','减少','升高','外源激素抑制上游分泌']
      }[p];
      rows=[['下丘脑','TRH',changes[0]],['垂体','TSH',changes[1]],['甲状腺','血中甲状腺激素',changes[2]]];
      feedback=pit?'对下丘脑的反馈抑制减弱':p==='no_iodine'?'对两级的反馈抑制减弱':p==='excess_th'?'对两级的反馈抑制增强':'负反馈抑制下丘脑和垂体';
      result=changes[3]; note=p==='excess_th'?'区分血中总水平与自身分泌量':'TRH 促进垂体分泌 TSH';
    }else if(tab==='glucose'){
      const high=p==='high_sugar';
      rows=[['血液','葡萄糖',high?'浓度升高':'相对稳定'],['胰岛 B 细胞','胰岛素',high?'分泌增加':'维持基础分泌'],['多种靶细胞','葡萄糖利用和储存',high?'总体增加':'保持动态平衡']];
      feedback='血糖回落会减弱原有刺激';
      result=high?'摄取、利用和储存葡萄糖增加':'血糖的来源和去向保持动态平衡';
      note='血糖降低时，胰高血糖素等参与调节';
    }else{
      const dry=p==='dehydrate';
      rows=[['下丘脑','感受渗透压',dry?'细胞外液渗透压升高':'渗透压适宜'],['垂体后叶','抗利尿激素',dry?'释放增加':'正常释放'],['肾小管和集合管','水的重吸收',dry?'增强':'保持动态平衡']];
      feedback='渗透压回落使原有刺激减弱';
      result=dry?'尿量减少，水分散失减少':'水的摄入与排出保持动态平衡';
      note='下丘脑合成抗利尿激素，大脑皮层产生渴觉';
    }
    rows.forEach(function(row,i){
      text('hs-site-'+i,row[0]); text('hs-msg-'+i,row[1]); text('hs-res-'+i,row[2]);
      text('hs-k'+i,row[1]+' · '+row[2]);
      const broken=pit&&i===1;
      attr('hs-box-'+i,'fill',broken?'url(#hs-g-risk)':'url(#hs-g-info)');
      attr('hs-box-'+i,'stroke',broken?'var(--risk)':'var(--info)');
    });
    show('hs-second',axis&&!pit); show('hs-down',!pit); show('hs-up',!pit);
    text('hs-feedback-label',feedback); text('hs-first',result); text('hs-last',note);
  }
  bind(['hs-tab','hs-perturb'],[],'hs-reset',draw);
"""
    return _panel(
        "hs",
        "paper",
        "分级调节和负反馈",
        "选择情境观察调节信号、靶器官和反馈方向。",
        controls,
        [("hs-k0", "起点"), ("hs-k1", "信号"), ("hs-k2", "效应")],
        svg,
        "上方回路表示负反馈。模型只考察选中调节途径的主要变化，忽略并发因素。",
        (
            "促甲状腺激素释放激素简称 TRH，促甲状腺激素简称 TSH。严重缺碘的示例假定代偿后甲状腺激素仍偏低。",
            "胰岛素能促进肌肉、脂肪等组织摄取葡萄糖，也能促进糖原的合成。肝糖原分解可补充血糖。",
            "抗利尿激素由下丘脑神经分泌细胞合成，经垂体后叶释放。渗透压变化还可影响饮水行为。",
        ),
        script,
        height=338,
    )


@bilingual("bio_plasmid_digest_gel_v1")
def _build_bio_plasmid_digest_gel(params: dict[str, Any]) -> str:
    """Read four abstract restriction maps. All examples conserve total length."""
    if comparison := _topic_view(params, "instrument"):
        return comparison
    controls = _choice(
        "gel-map",
        "环形 DNA 图谱",
        [
            ("EcoRI+BamHI", "图甲"),
            ("EcoRI+HindIII", "图乙"),
            ("BamHI+SmaI", "图丙"),
            ("EcoRI_single", "图丁"),
        ],
        params.get("enzymes"),
    )
    controls += _choice(
        "gel-unit", "统计对象", [("bands", "不同带位"), ("fragments", "线性片段")], "bands"
    )
    marks = "".join(
        f"""<line x1="369" x2="413" y1="{y}" y2="{y}" stroke="var(--text-2)" stroke-width="3"/>
<text class="ts" x="355" y="{y + 4}" text-anchor="end">{bp}</text>"""
        for bp, y in [(4800, 80), (3600, 114), (3000, 136), (2400, 162), (1800, 196), (1200, 244)]
    )
    svg = (
        """<g data-s="1">
<text class="th" x="153" y="30">环形 DNA · 4800 bp</text>
<circle cx="153" cy="159" r="91" fill="url(#gel-g-acc)" stroke="var(--accent)" stroke-width="6"/>
<path id="gel-arc" d="M153 68 A91 91 0 0 1 244 159" stroke="var(--info)" stroke-width="6" fill="none"/>
<circle cx="153" cy="68" r="7" fill="var(--risk)" stroke="var(--surface)"/>
<circle id="gel-second" cx="244" cy="159" r="7" fill="var(--risk)" stroke="var(--surface)"/>
<text id="gel-a" x="153" y="155" class="th lk-halo">片段一</text>
<text id="gel-b" x="153" y="180" class="th lk-halo">片段二</text>
</g><g data-s="2">
<text class="th" x="369" y="30">标尺（bp）</text>
<text class="th" x="514" y="30">样本</text>
<rect x="292" y="49" width="307" height="224" rx="9" fill="url(#gel-g-info)" stroke="var(--info)"/>
<path d="M440 58 V264" stroke="var(--border-bright)" stroke-dasharray="5 5"/>
"""
        + marks
        + """
<rect id="gel-band1" x="475" y="242" width="78" height="4" rx="2" fill="var(--info)"/>
<rect id="gel-band2" x="475" y="112" width="78" height="4" rx="2" fill="var(--accent)"/>
<path d="M578 75 V251" stroke-width="2" stroke="var(--text-2)" marker-end="url(#gel-ah-txt)"/></g>
<g data-s="3">
<rect x="34" y="291" width="565" height="44" rx="10" fill="url(#gel-g-ok)" stroke="var(--border)"/>
<text class="th" id="gel-reason" x="316" y="318">比较片段数和带位数</text></g>"""
    )
    script = """
  function draw(){
    const a={'EcoRI+BamHI':1200,'EcoRI+HindIII':1800,'BamHI+SmaI':2400,'EcoRI_single':4800}[value('gel-map')];
    const b=4800-a, two=b>0, bands=two&&a!==b?2:1, theta=2*Math.PI*a/4800;
    const pos={4800:80,3600:114,3000:136,2400:162,1800:196,1200:244};
    const x=153+91*Math.sin(theta),y=159-91*Math.cos(theta);
    show('gel-second',two); show('gel-arc',two);
    attr('gel-second','cx',x); attr('gel-second','cy',y);
    attr('gel-arc','d','M153 68 A91 91 0 0 1 '+x+' '+y);
    text('gel-a',a+' bp'); text('gel-b',two?b+' bp':'一条线性分子');
    attr('gel-band1','y',pos[a]-2); attr('gel-band2','y',pos[two?b:a]-2);
    show('gel-band2',bands===2);
    attr('gel-band1','fill',two&&bands===2?'var(--info)':'var(--accent)');
    const focus=value('gel-unit')==='bands';
    for(let i=1;i<=2;i++)attr('gel-band'+i,'opacity',focus?1:0.5);
    text('gel-fragments',(two?2:1)+' 个断点 · '+(two?2:1)+' 个片段');
    text('gel-count',bands+' 个带位'); text('gel-total',(two?a+' + '+b+' = ':'')+'4800 bp');
    text('gel-reason',focus?(a===b?'两个等长片段迁移到同一带位':two?'较短片段迁移得更远':'一个断点使环形分子线性化'):
      two?'沿环读两段弧长，长度之和为全长':'一个断点得到一个全长片段');
  }
  bind(['gel-map','gel-unit'],[],'gel-reset',draw);
"""
    return _panel(
        "gel",
        "instrument",
        "环形 DNA 的断点与电泳图",
        "四幅独立记录的分子全长相同，红点表示不同的断点。",
        controls,
        [("gel-fragments", "片段数"), ("gel-count", "带位数"), ("gel-total", "长度守恒")],
        svg,
        "右图箭头表示迁移方向。对照标尺，先读每个带位的片段长度，再核对总长。",
        (
            "环形双链 DNA 有一个或多个不同的完整断点时，片段数等于断点数。线性 DNA 有相同数量的内部断点时，片段多一个。",
            "图中各片段均为线性双链 DNA，假定不同长度的片段能够完全分辨。等长片段可以共用一个带位。",
            "同一带位只说明表观长度相同，不能由此断定两条分子的碱基序列相同。",
        ),
        script,
        height=352,
    )
