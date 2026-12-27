"""High School Physics Kit v2 interactive template builders — Part A (5 templates)."""

from __future__ import annotations

from typing import Any

from ..shell import (
    _defs_4layer,
    _safe_float,
    _safe_int,
    _safe_str,
    _seg_group,
)
from .h_phys_b import _experiment
from .h_phys_labels import _MECHANICS_CIRCUITS as _LAB_TERMS


def _build_phys_fbd_incline(params: dict[str, Any]) -> str:
    theta = _safe_int(params.get("theta", 30), 30, lo=10, hi=60)
    mu = _safe_float(params.get("mu", 0.20), 0.20, lo=0.0, hi=0.60)
    alpha = _safe_int(params.get("alpha", 0), 0, lo=-20, hi=60)
    mode = _safe_str(params.get("mode"), "incline")
    if mode not in ("incline", "triangle"):
        mode = "incline"
    tri_disp = "inline" if mode == "triangle" else "none"
    inc_disp = "none" if mode == "triangle" else "inline"
    body = f"""<section class="ctrl-bar">
  <label for="inc-theta">倾角 θ <strong id="inc-theta-v">{theta}°</strong>
    <input class="lk-slider" id="inc-theta" type="range" min="10" max="60" value="{theta}" aria-label="调整斜面倾角"></label>
  <label for="inc-alpha">拉力偏角 α <strong id="inc-alpha-v">{alpha}°</strong>
    <input class="lk-slider" id="inc-alpha" type="range" min="-20" max="60" value="{alpha}" aria-label="调整拉力偏角"></label>
  <button type="button" id="inc-tri-btn" class="tab-btn{" is-on" if mode == "triangle" else ""}" aria-pressed="{"true" if mode == "triangle" else "false"}" aria-label="切换动态平衡三力封闭三角形">动态平衡三力封闭三角形</button>
  <label id="inc-pull-row" for="inc-pull">拉力 <strong id="inc-pull-v">0 mg</strong>
    <input class="lk-slider" id="inc-pull" type="range" min="0" max="120" value="{35 if alpha else 0}" aria-label="改变以重力为单位的拉力"></label>
  <label id="inc-mu-row" for="inc-mu">摩擦因数 μ <strong id="inc-mu-v">{mu:.2f}</strong>
    <input class="lk-slider" id="inc-mu" type="range" min="0" max="60" step="any" value="{mu * 100}" aria-label="调整摩擦因数"></label>
  <button type="button" id="inc-move" class="tab-btn" aria-pressed="false">初态设为上滑</button>
  <button type="button" id="inc-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 388" role="img" aria-label="真实受力与重力分解的对照">
      <title>斜面上的受力分析</title>
      <desc>橙色拉力与蓝色支持力均可变，绿色箭头表示接触面的摩擦力。</desc>
      {_defs_4layer("inc")}
      <rect x="0" y="0" width="640" height="388" fill="url(#inc-dots)"></rect>
      <rect x="408" y="53" width="216" height="311" rx="12" fill="var(--surface)" stroke="var(--border)"></rect>
      <text id="inc-panel" class="th" x="516" y="91" text-anchor="middle">重力分解</text>
      <g id="inc-tri-nl"><text class="t lk-var" id="inc-l-para" x="516" y="285" text-anchor="middle">mg sin θ</text></g>
      <g id="inc-tri-fl"><text class="t lk-var" id="inc-l-norm" x="516" y="330" text-anchor="middle">mg cos θ</text></g>
      <g id="inc-g-incline" style="display:{inc_disp}">
        <g data-s="1">
          <polygon id="inc-wedge" points="44,301 358,301 358,119" fill="url(#inc-g-info)" stroke="var(--border-bright)" stroke-width="2.4"></polygon>
          <rect id="inc-blk" x="167" y="170" width="60" height="38" rx="4" fill="var(--surface)" stroke="var(--text)" stroke-width="2"></rect>
          <text class="t lk-var" id="inc-blk-t" x="32" y="34">真实受力</text>
        </g>
        <g data-s="2" data-ref="mg">
          <line id="inc-v-mg" x1="190" y1="194" x2="190" y2="306" stroke="var(--text)" stroke-width="2.8" marker-end="url(#inc-ah-txt)"></line>
          <text class="ve-el lk-halo" id="inc-l-mg" x="201" y="308">mg</text>
          <path fill="none" id="inc-p-n" stroke="var(--info)" stroke-width="2.6" marker-end="url(#inc-ah-info)" d="M190 194 L140 107"></path>
          <path fill="none" id="inc-p-fric" stroke="var(--ok)" stroke-width="2.6" marker-end="url(#inc-ah-ok)" d="M200 211 L216 202"></path>
          <path fill="none" id="inc-p-pull" stroke="var(--accent)" stroke-width="2.6" marker-end="url(#inc-ah-acc)" d="M190 194 L200 185" style="display:none"></path>
          <text class="t lk-halo" id="inc-l-n" x="44" y="365" fill="var(--info)">N</text>
          <text class="t lk-halo" id="inc-l-fric" x="165" y="365" fill="var(--ok)">f</text>
          <text class="t lk-halo" id="inc-l-force" x="300" y="365" fill="var(--accent)">F</text>
        </g>
        <g data-s="3" data-ref="decomp">
          <path id="inc-p-para" fill="none" stroke="var(--info)" stroke-width="2.5" d="M522 126 L469 157" marker-end="url(#inc-ah-info)"></path>
          <path id="inc-p-norm" fill="none" stroke="var(--info)" stroke-width="2.5" d="M469 157 L522 248" marker-end="url(#inc-ah-info)"></path>
          <line x1="522" y1="126" x2="522" y2="248" stroke="var(--text)" stroke-width="2.6" stroke-dasharray="4 4" marker-end="url(#inc-ah-txt)"></line>
        </g>
      </g>
      <g id="inc-g-tri" style="display:{tri_disp}">
        <line x1="304" y1="126" x2="304" y2="312" stroke="var(--text)" stroke-width="3" marker-end="url(#inc-ah-txt)"></line>
        <text class="t lk-halo" x="324" y="226">mg</text>
        <line id="inc-tri-n" x1="304" y1="312" x2="223" y2="173" stroke="var(--info)" stroke-width="3" marker-end="url(#inc-ah-info)"></line>
        <line id="inc-tri-f" x1="223" y1="173" x2="304" y2="126" stroke="var(--accent)" stroke-width="3" marker-end="url(#inc-ah-acc)"></line>
        <circle id="inc-tri-v" cx="223" cy="173" r="4" fill="var(--accent)"></circle>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>α 从沿斜面向上方向量起，离开斜面为正。蓝色为支持力，绿色为摩擦力，橙色为拉力。</figcaption>
  <ol class="ve-cap">
    <li>先给定拉力或取零。设最大静摩擦力等于滑动摩擦力。由静止释放时，比较所需静摩擦力与上限。</li>
    <li>若物块已经上滑，摩擦力沿斜面向下。重力分解图里的分力不能和重力一起重复计算。</li>
    <li>切换到光滑面。保持倾角不变，拉力垂直于支持力时，维持平衡所需的拉力最小。若计算需要负支持力，三力不能闭合。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="inc-para">沿斜面分力</span>
  <span class="pill" id="inc-norm">支持力</span>
  <span class="pill" id="inc-state">运动条件</span>
  <span class="pill" id="inc-max">μN</span>
  <span class="pill" id="inc-tri-read">平衡判据</span>
</div>"""
    js = """
  var original=by('inc-tri-btn').getAttribute('aria-pressed')==='true',triangle=original,moving=false;
  var eps=1e-9,rad=Math.PI/180;
  function render(){
    var theta=val('inc-theta'),alpha=val('inc-alpha'),mu=val('inc-mu')/100,load=val('inc-pull')/100;
    var s=Math.sin(theta*rad),c=Math.cos(theta*rad),sa=Math.sin(alpha*rad),ca=Math.cos(alpha*rad);
    var ux=Math.cos((theta+alpha)*rad),uy=-Math.sin((theta+alpha)*rad);
    txt('inc-theta-v',theta+'°');txt('inc-alpha-v',alpha+'°');
    txt('inc-mu-v',num(mu,3));txt('inc-pull-v',num(load,2)+' mg');
    show('inc-g-incline',!triangle);show('inc-g-tri',triangle);
    ['inc-pull-row','inc-mu-row','inc-move'].forEach(function(id){show(id,!triangle);});
    toggle('inc-tri-btn',triangle);toggle('inc-move',moving);
    txt('inc-move',moving?say('初态为上滑','Sliding upward'):say('初态为静止','At rest initially'));
    txt('inc-para',say('重力沿面向下 ','Down-slope weight ')+num(s,3)+' mg');

    // Tangential balance sets the candidate force. A passive plane cannot exert tension.
    var need=s/ca,normal=c-need*sa,can=normal>=-eps,contact=normal>eps;
    var nx=304-186*s*(contact?normal:0),ny=312-186*c*(contact?normal:0);
    ln('inc-tri-n',304,312,nx,ny);show('inc-tri-n',contact);
    ln('inc-tri-f',nx,ny,nx+186*need*ux,ny+186*need*uy);
    dot('inc-tri-v',nx,ny);
    txt('inc-panel',triangle?say('光滑斜面','Smooth plane'):say('重力分解','Weight components'));
    move('inc-l-para',516,triangle?170:285);
    move('inc-l-norm',516,triangle?237:330);
    show('inc-tri-read',triangle);show('inc-max',!triangle);
    txt(triangle?'inc-max':'inc-tri-read','');
    if(triangle){
      txt('inc-l-para',can?'N = '+num(normal,3)+' mg':say('需要负支持力','Negative N needed'));
      txt('inc-l-norm','F = '+num(need,3)+' mg');
      txt('inc-norm',can?'N = '+num(normal,3)+' mg':say('支持力不能为负','The plane cannot pull'));
      txt('inc-state',!can?say('沿面平衡所需拉力会使物块离面','The required pull lifts the block'):
        contact?say('支持力垂直斜面，三力闭合','Normal to plane, forces close'):say('临界接触，拉力与重力平衡','Just in contact, pull balances weight'));
      txt('inc-tri-read',can?'F = '+num(need,3)+' mg | Fmin = '+num(s,3)+' mg':
        say('实际 N = 0，不能维持平衡','Actual N = 0, no equilibrium'));
      return;
    }

    var react=c-load*sa,N=react>eps?react:0,net=s-load*ca,limit=mu*N;
    txt('inc-max','μN = '+num(limit,4)+' mg'+(load===0?say(' | F 为零，α 不影响受力',' | Zero pull, α has no effect'):''));
    var slip=moving||Math.abs(net)>limit+eps;
    var friction=N===0?0:slip?(moving?-limit:Math.sign(net)*limit):net;
    var state;
    if(react < -eps)state=say('离面，摩擦消失','Loses contact');
    else if(!N)state=say('临界接触，无摩擦','Just touching');
    else if(moving)state=say('已上滑','Sliding upward');
    else if(slip)state=net>0?say('由静止向下滑','Starts down'):say('由静止向上滑','Starts up');
    else if(Math.abs(Math.abs(net)-limit)<=eps&&limit>0)state=say('静止，达到静摩擦上限','Limiting equilibrium');
    else state=say('静止，沿面合力为零','At rest, net force is zero');
    txt('inc-state',state+' | f = '+num(Math.abs(friction),3)+' mg'+(Math.abs(friction)<=eps?'':friction>0?say(' 向上',' up'):say(' 向下',' down')));
    txt('inc-norm','N = '+num(N,3)+' mg');

    var X=206,Y=195,span=162,x=X-19*s,y=Y-19*c,L=108;
    var l=X-span*c,r=X+span*c,b=Y+span*s;
    attrs('inc-wedge',{points:pt(l,b)+' '+pt(r,b)+' '+pt(r,Y-span*s)});
    attrs('inc-blk',{x:x-30,y:y-19,transform:'rotate('+(-theta)+' '+pt(x,y)+')'});
    ln('inc-v-mg',x,y,x,y+L);move('inc-l-mg',x+10,y+L+4);
    arr('inc-p-n',x,y,-L*N*s,-L*N*c);arr('inc-p-pull',x,y,L*load*ux,L*load*uy);
    arr('inc-p-fric',X,Y,L*friction*c,-L*friction*s);
    txt('inc-l-n','N '+num(N,2));txt('inc-l-fric','f '+num(Math.abs(friction),2));txt('inc-l-force','F '+num(load,2));
    var dx=-122*s*c,dy=122*s*s;
    arr('inc-p-para',522,126,dx,dy);arr('inc-p-norm',522+dx,126+dy,-dx,122-dy);
    txt('inc-l-para','mg sin θ = '+num(s,3)+' mg');
    txt('inc-l-norm','mg cos θ = '+num(c,3)+' mg');
  }
  listen('inc-tri-btn',function(){triangle=!triangle;render();});
  listen('inc-move',function(){moving=!moving;render();});
  controls('inc-theta inc-mu inc-alpha inc-pull','inc-reset',render,function(){triangle=original;moving=false;});
"""
    return _experiment(
        _LAB_TERMS,
        params,
        register="blueprint",
        title="斜面受力与动态平衡三力封闭三角形",
        subtitle="力用重力作单位。改变初态和拉力，看摩擦方向能否改变。再切换到光滑面寻找平衡。",
        body_html=body,
        script_js=js,
    )


def _build_phys_circuit_ohm(params: dict[str, Any]) -> str:
    emf = _safe_float(params.get("emf", 12.0), 12.0, lo=1.0, hi=50.0)
    r_int = _safe_float(params.get("r_int", 1.0), 1.0, lo=0.1, hi=10.0)
    r1 = _safe_float(params.get("r1", 6.0), 6.0, lo=1.0, hi=12.0)
    r2 = _safe_float(params.get("r2", 3.0), 3.0, lo=1.0, hi=12.0)
    meter_mode = _safe_str(params.get("meter_mode"), "ideal")
    if meter_mode not in ("ideal", "outer", "inner", "er_out", "er_in"):
        meter_mode = "ideal"
    seg_meter = _seg_group(
        "cir-meter",
        "伏安法内外接与测E,r表阻开关",
        [
            ("ideal", "理想电表"),
            ("outer", "伏安外接"),
            ("inner", "伏安内接"),
            ("er_out", "测电源，V 跨电源"),
            ("er_in", "测电源，V 跨负载"),
        ],
        meter_mode,
    )
    study_mode = _safe_str(params.get("study"), "dc")
    if study_mode not in ("dc", "ac", "gauge"):
        study_mode = "dc"
    load = _safe_str(params.get("ac_load"), "sine")
    if load not in ("sine", "half", "open"):
        load = "sine"
    gauge = _safe_str(params.get("gauge_kind"), "20")
    if gauge not in ("10", "20", "50", "screw"):
        gauge = "20"
    study = _seg_group(
        "cir-study",
        "选择实验",
        [("dc", "直流"), ("ac", "交流"), ("gauge", "量具")],
        study_mode,
    )
    wiring = _seg_group(
        "ac-load",
        "副边负载",
        [("sine", "电阻"), ("half", "半波整流"), ("open", "空载")],
        load,
    )
    body = f"""<section class="ctrl-bar">
  {study}
  <button type="button" id="cir-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div id="cir-ac" style="display:none">
<section class="ctrl-bar">
  {wiring}
  <label for="ac-u">U₁ <strong id="ac-u-v"></strong>
    <input class="lk-slider" id="ac-u" type="range" min="1" max="12" step="0.5" value="{min(12, round(2 * emf) / 2)}" aria-label="原线圈电压有效值"></label>
  <label for="ac-n">N₂ <strong id="ac-n-v"></strong>
    <input class="lk-slider" id="ac-n" type="range" min="40" max="400" step="20" value="100" aria-label="副线圈匝数"></label>
  <label id="ac-res" for="ac-r">R <strong id="ac-r-v"></strong>
    <input class="lk-slider" id="ac-r" type="range" min="1" max="20" step="any" value="{r1}" aria-label="负载电阻"></label>
  <label for="ac-p">φ <strong id="ac-p-v"></strong>
    <input class="lk-slider" id="ac-p" type="range" min="0" max="360" step="1" value="60" aria-label="相位"></label>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>副边端电压</span><strong id="ac-sec"></strong></div>
  <div class="lk-kpi"><span id="ac-kl">电阻电压</span><strong id="ac-rms"></strong></div>
  <div class="lk-kpi"><span>有功功率</span><strong id="ac-power"></strong></div>
</div>
<figure id="ac-fig" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="副边正弦电压与负载波形">
      <title>理想变压器与整流</title>
      <g data-s="1">
        <text x="320" y="35" id="ac-name" class="th" text-anchor="middle"></text>
        <path d="M92 57 V307 M84 187 H592 M212 182 V192 M332 182 V192 M452 182 V192 M572 182 V192" fill="none" stroke="var(--text)" stroke-width="1.7"></path>
        <path d="M92 77 H572 M92 297 H572" fill="none" stroke="var(--border)" stroke-dasharray="4 5"></path>
        <text id="ac-high" x="81" y="82" class="t" text-anchor="end"></text>
        <text x="81" y="192" class="t" text-anchor="end">0</text>
        <text id="ac-low" x="81" y="302" class="t" text-anchor="end"></text>
        <text x="92" y="333" class="t" text-anchor="middle">0</text><text x="212" y="333" class="t" text-anchor="middle">5</text>
        <text x="332" y="333" class="t" text-anchor="middle">10</text><text x="452" y="333" class="t" text-anchor="middle">15</text>
        <text x="572" y="333" class="t" text-anchor="middle">20</text><text x="609" y="333" class="t" text-anchor="middle">ms</text>
      </g>
      <g data-s="2">
        <path id="ac-sine" fill="none" stroke="var(--info)" stroke-width="3" stroke-dasharray="7 4"></path>
        <path id="ac-work" fill="none" stroke="var(--accent)" stroke-width="3.5"></path>
        <path id="ac-level" fill="none" stroke="var(--ok)" stroke-width="2" stroke-dasharray="4 5"></path>
        <path id="ac-track" fill="none" stroke="var(--text)" stroke-width="1.4"></path>
        <circle id="ac-dot" r="6" fill="var(--text)"></circle>
        <text x="320" y="376" class="th" id="ac-read" text-anchor="middle"></text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>纵轴为电压，单位伏。蓝虚线是副边电压，橙线是电阻电压，绿虚线标出所观察波形的有效值。空载只观察副边。</figcaption>
  <ol class="ve-cap">
    <li>理想变压器原线圈 200 匝，输入 50 Hz 正弦电压。匝数比决定原副边电压比。只使用模拟电源。</li>
    <li>半波模式在副边串联理想二极管和电阻，不加滤波。负半周二极管截止，电阻两端电压为零。副边端电压仍是正弦波。</li>
    <li>副边端电压和电流均显示有效值。平均功率等于电阻电压有效值的平方除以电阻。电流为半波时，不能直接用副边电压与电流的有效值相乘求有功功率。</li>
  </ol>
</figure>
<div class="readout">
  <span id="ac-ratio" class="pill"></span>
  <span id="ac-mean" class="pill"></span>
  <span id="ac-current" class="pill"></span>
  <span id="ac-heat" class="pill"></span>
</div>
</div>
<div id="cir-gauge" style="display:none">
<section class="ctrl-bar">
  {_seg_group("g-rule", "量具", [("10", "10"), ("20", "20"), ("50", "50"), ("screw", "螺旋测微器")], gauge)}
  <label for="g-span">移动量爪或测杆 <input class="lk-slider" id="g-span" type="range" min="2300" max="21000" step="1" value="7246" aria-label="改变开口大小"></label>
  <label for="g-err">零点示值 <strong id="g-err-v"></strong>
    <input class="lk-slider" id="g-err" type="range" min="-2" max="2" step="1" value="0" aria-label="调整零点偏差"></label>
</section>
<figure class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 370" role="img" aria-label="游标对齐或测微器读数示意图">
      <title>借助刻度估计长度</title>
      <text x="320" y="40" class="th" id="g-top" text-anchor="middle"></text>
      <path id="g-main" fill="none" stroke="var(--text)" stroke-width="1.8"></path>
      <path id="g-move" fill="none" stroke="var(--accent)" stroke-width="1.8"></path>
      <path id="g-sight" fill="none" stroke="var(--info)" stroke-width="2.5"></path>
      {"".join(f'<text id="g-n{j}" class="t" text-anchor="middle"></text>' for j in range(25))}
      <text id="g-index" class="th" x="320" y="327" text-anchor="middle"></text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>上方数字选择游标格数。读出游标零线左边的整毫米数（含恰好对齐），加上对齐格数乘分度值。蓝色标出对齐位置。示意图将读数吸附到最近刻度。</figcaption>
  <ol class="ve-cap">
    <li>螺旋测微器每转前进半毫米，鼓轮 50 格。先读出左边露出的整毫米与半毫米，再沿基准线读鼓轮，估读到千分之一毫米。</li>
    <li>测前检查零点。校正读数等于测量示值减去带正负号的零点示值。多次测量不能消除固定零偏。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="g-base"></span>
  <span class="pill" id="g-result"></span>
</div>
</div>
<div id="cir-dc">
<section class="ctrl-bar">
  <label for="cir-r1">R₁ <strong id="cir-r1-v">{r1:g} Ω</strong>
    <input class="lk-slider" id="cir-r1" type="range" min="1" max="12" step="any" value="{r1}" aria-label="调整电阻一"></label>
  <label for="cir-r2">R₂ <strong id="cir-r2-v">{r2:g} Ω</strong>
    <input class="lk-slider" id="cir-r2" type="range" min="1" max="12" step="any" value="{r2}" aria-label="调整电阻二"></label>
  <label for="cir-e">E <strong id="cir-e-v">{emf:g} V</strong>
    <input class="lk-slider" id="cir-e" type="range" min="1" max="50" step="any" value="{emf}" aria-label="电源电动势"></label>
  <label for="cir-r">r <strong id="cir-r-v">{r_int:g} Ω</strong>
    <input class="lk-slider" id="cir-r" type="range" min="0.1" max="10" step="any" value="{r_int}" aria-label="电源内阻"></label>
  <button type="button" id="cir-mode" aria-pressed="true" aria-label="切换串并联">并联</button>
  {seg_meter}
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>负载等效电阻</span><strong id="cir-k-r">2.00 Ω</strong></div>
  <div class="lk-kpi"><span>电流表示数</span><strong id="cir-k-i">4.00 A</strong></div>
  <div class="lk-kpi"><span>电压表示数</span><strong id="cir-k-u">8.00 V</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="实际测量电路和路端电压占比">
      <title>电表与负载的连接</title>
      <desc>沿导线找电流分支和电压表两接点。长极板为正，短极板为负。</desc>
      {_defs_4layer("cir")}
      <rect x="0" y="0" width="640" height="400" fill="url(#cir-dots)"></rect>
      <g data-s="1">
        <path d="M65 110 V161 M65 180 V214 M65 260 V289 H580 V110" fill="none" stroke="var(--text)" stroke-width="2.6"></path>
        <line x1="41" y1="161" x2="89" y2="161" stroke="var(--text)" stroke-width="2.5"></line>
        <line x1="53" y1="180" x2="77" y2="180" stroke="var(--text)" stroke-width="5"></line>
        <rect x="55" y="214" width="20" height="46" rx="2" fill="var(--surface)" stroke="var(--text)" stroke-width="2.4"></rect>
        <text class="t lk-var" x="22" y="175">E</text>
        <text class="t lk-var" x="27" y="242">r</text>
        <text class="t" x="88" y="146">+</text>
        <text class="t" x="88" y="196">−</text>
        <path id="cir-wire" d="M65 110 H169 M211 110 H310" fill="none" stroke="var(--text)" stroke-width="2.6"></path>
        <circle id="cir-m-a" cx="190" cy="110" r="21" fill="var(--surface)" stroke="var(--info)" stroke-width="2.4"></circle>
        <text class="th" id="cir-ma-t" x="190" y="116" text-anchor="middle">A</text>
      </g>
      <g data-s="2" data-ref="req">
        <path id="cir-load" d="M310 110 H402 M488 110 H580 M310 110 V224 H402 M488 224 H580" fill="none" stroke="var(--text)" stroke-width="2.6"></path>
        <rect id="cir-b1" x="402" y="96" width="86" height="28" rx="2" fill="var(--surface)" stroke="var(--accent)" stroke-width="2.5"></rect>
        <rect id="cir-b2" x="402" y="210" width="86" height="28" rx="2" fill="var(--surface)" stroke="var(--accent)" stroke-width="2.5"></rect>
        <text class="t lk-var" id="cir-t1" x="445" y="79" text-anchor="middle">R₁</text>
        <text class="t lk-var" id="cir-t2" x="445" y="193" text-anchor="middle">R₂</text>
        <circle id="cir-j1" cx="310" cy="110" r="4" fill="var(--text)"></circle>
        <circle id="cir-j2" cx="580" cy="224" r="4" fill="var(--text)"></circle>
        <path id="cir-vwire" d="M124 110 V179 M124 221 V289" fill="none" stroke="var(--accent)" stroke-width="2.5"></path>
        <circle id="cir-j3" cx="124" cy="110" r="4" fill="var(--text)"></circle>
        <circle id="cir-j4" cx="124" cy="289" r="4" fill="var(--text)"></circle>
        <circle id="cir-m-v" cx="124" cy="200" r="21" fill="var(--surface)" stroke="var(--accent)" stroke-width="2.4"></circle>
        <text class="th" id="cir-mv-t" x="124" y="206" text-anchor="middle">V</text>
      </g>
      <g data-s="3" class="ve-vals">
        <path d="M61 343 H395" stroke="var(--border)" stroke-width="13" fill="none"></path>
        <path id="cir-u-bar" d="M61 343 H283.7" stroke="var(--ok)" stroke-width="13" fill="none"></path>
        <text class="t lk-var" id="cir-source" x="66" y="72">E</text>
        <text class="t lk-var" id="cir-u-lbl" x="420" y="349">U/E = 66.7%</text>
        <text class="th lk-halo" id="cir-svg-note" x="320" y="37" text-anchor="middle">理想电表</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>电流表内阻 0.5 Ω，电压表内阻 200 Ω。理想模式忽略表阻影响。图下绿条表示路端电压占电动势的比例。</figcaption>
  <ol class="ve-cap">
    <li>电源总电流要计入电压表支路。电源电动势等于路端电压与内阻电压降之和。</li>
    <li>测负载时，内接把电流表内阻算入测量值。外接把电压表电流算入读数，测得的是并联等效电阻。</li>
    <li>测电源时，固定电源和接法，改变负载得到多组读数。电压表示数对电流表示数作图，截距和斜率绝对值给出电动势和内阻的测量值。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="cir-req">含表外阻</span>
  <span class="pill" id="cir-i">电源总电流</span>
  <span class="pill" id="cir-u">路端电压</span>
  <span class="pill" id="cir-bias">理想电表</span>
</div>
</div>"""
    js = """
  var panels=segment('cir-study',render),wiring=segment('ac-load',render);
  function alternating(){
    var n=val('ac-n'),k=n/200,e=val('ac-u'),R=val('ac-r'),angle=val('ac-p');
    var end=wiring.value(),half=end==='half',open=end==='open';
    var U=e*k,top=U*Math.SQRT2,rms=half?top/2:U,avg=half?top/Math.PI:0;
    var I=open?0:rms/R,P=rms*I;
    function wave(deg){
      var y=Math.sin(deg*Math.PI/180);
      return half&&y<0?0:y;
    }
    var x=92+480*angle/360,y=187-110*wave(angle),raw=[],rect=[];
    for(var i=0;i<=360;i+=2){
      var X=92+480*i/360;
      raw.push((i?'L':'M')+pt(X,187-110*Math.sin(i*Math.PI/180)));
      rect.push((i?'L':'M')+pt(X,187-110*wave(i)));
    }
    show('ac-res',!open);show('ac-work',!open);
    draw('ac-sine',raw.join(' '));draw('ac-work',rect.join(' '));
    draw('ac-level','M92 '+(187-110*rms/top)+' H572');
    draw('ac-track','M'+pt(x,64)+' V306');dot('ac-dot',x,y);
    txt('ac-u-v',num(e,1)+' V');txt('ac-n-v',n);txt('ac-p-v',angle+'°');txt('ac-r-v',num(R,3)+' Ω');
    txt('ac-high',num(top,2));txt('ac-low',num(-top,2));
    txt('ac-name',open?say('空载副边电压','Open secondary'):half?say('半波整流','Half-wave output'):say('纯电阻正弦交流','Resistive AC load'));
    txt('ac-read','t = '+num(angle/18,3)+' ms      u = '+num(top*wave(angle),4)+' V');
    txt('ac-sec',num(U,4)+' V');txt('ac-kl',open?say('空载峰值','Open peak'):say('电阻电压','Resistor voltage'));
    txt('ac-rms',num(open?top:rms,4)+' V');txt('ac-power',num(P,5)+' W');
    txt('ac-ratio','N₂/N₁ = U₂/U₁ = '+num(k,2));
    txt('ac-mean',say('整周期平均电压 ','Cycle mean ')+num(avg,5)+' V');
    txt('ac-current','I₁ = '+num(k*I,5)+' A | I₂ = '+num(I,5)+' A');
    txt('ac-heat',say('每周期发热 ','Heat per cycle ')+num(P/50,6)+' J');
  }
  var rules=segment('g-rule',render);
  function gauge(){
    // Keep readings in micrometres. Snap the vernier only, interpolate the micrometer scale.
    var pick=rules.value(),micro=pick==='screw',N=+pick||50,q=micro?1:1000/N,d=micro?3:N===10?1:2;
    var zero=val('g-err')*q,v=Math.floor(val('g-span')/q+0.5)*q+zero,m=Math.floor(v/1000),f=v%1000;
    var i,j,X,Y,M=0,main=[],moveable=[],line,base=v-v%(micro?500:1000);
    function label(x,y,value){
      var id='g-n'+M++;
      txt(id,value);move(id,x,y);
    }
    function mm(x){return num(x/1000,d)+' mm';}
    if(!micro){
      var gap=520/(N+2),start=56+gap*(1+f/1000),index=f/q;
      main.push('M56 183 H576');moveable.push('M'+start+' 194 h'+gap*(N-1));
      for(i=0;i<=N+2;i++){
        X=56+i*gap;main.push('M'+pt(X,183)+' v'+((i-1)%5===0?-42:-24));
        if((i-1)%5===0)label(X,126,m+i-1);
      }
      for(i=0;i<=N;i++){
        X=start+i*gap*(N-1)/N;moveable.push('M'+pt(X,194)+' v'+(i%5===0?40:24));
        if(i%5===0)label(X,260,i);
      }
      line='M'+pt(56+gap*(1+index),146)+' V230';
      txt('g-top',say('游标格数 ','Vernier divisions ')+N+'    Δ = '+mm(q));
      txt('g-index',say('对齐第 ','Aligned mark ')+index+say(' 格',''));
    }else{
      var edge=307+110*f/1000,div=(f%500)/10;
      main.push('M45 182 H'+edge);
      for(i=-4;i<=1;i++){
        X=300+55*i;
        if(i>0&&f<500)continue;
        main.push('M'+pt(X,182)+' v'+(i%2?33:-44));
        if(!(i%2))label(X,124,m+i/2);
      }
      moveable.push('M'+pt(edge,71)+' V293');
      for(j=Math.ceil(div-8);j<=Math.floor(div+8);j++){
        Y=182+13*(div-j);
        moveable.push('M'+pt(edge,Y)+' h'+(j%5===0?56:32));
        if(j%5===0)label(edge+86,Y+6,(j+50)%50);
      }
      line='M'+pt(edge-50,182)+' h114';
      txt('g-top',say('螺旋测微器','Micrometer')+'    Δ = 0.01 mm');
      txt('g-index',say('鼓轮读数 ','Thimble ')+num(div,1)+say(' 格',' divisions'));
    }
    for(i=M;i<25;i++)txt('g-n'+i,'');
    draw('g-main',main.join(' '));draw('g-move',moveable.join(' '));draw('g-sight',line);
    txt('g-err-v',mm(zero));txt('g-base',mm(base)+' + '+mm(v-base)+' = '+mm(v));
    txt('g-result',say('校正后 ','Corrected ')+mm(v-zero));
  }
  var initial=true,parallel=true,meter=segment('cir-meter',render);
  function render(){
    var display=panels.value(),dc=display==='dc',ac=display==='ac',length=display==='gauge';
    show('cir-dc',dc);show('cir-ac',ac);show('cir-gauge',length);
    if(initial||ac)alternating();
    if(initial||length)gauge();
    if(!initial&&!dc)return;
    initial=false;
    var a=val('cir-r1'),b=val('cir-r2'),emf=val('cir-e'),r=val('cir-r'),mode=meter.value();
    var ideal=mode==='ideal',before=ideal||mode==='inner'||mode==='er_out';
    var RA=ideal?0:0.5,gV=ideal?0:1/200;
    var load=parallel?1/(1/a+1/b):a+b;
    // Voltage taps before A include its drop. After A the ammeter reads the sum of both branch currents.
    var branch=load+(before?RA:0),pair=1/(gV+1/branch),outside=pair+(before?0:RA);
    var total=emf/(r+outside),terminal=total*outside,U=pair*total,I=before?U/branch:total;
    var x=before?124:262;
    toggle('cir-mode',parallel);txt('cir-mode',parallel?say('并联','Parallel'):say('串联','Series'));
    txt('cir-r1-v',num(a,2)+' Ω');txt('cir-r2-v',num(b,2)+' Ω');
    txt('cir-e-v',num(emf,2)+' V');txt('cir-r-v',num(r,2)+' Ω');
    txt('cir-t1','R₁ = '+num(a,2)+' Ω');txt('cir-t2','R₂ = '+num(b,2)+' Ω');
    draw('cir-load',parallel?'M310 110 H402 M488 110 H580 M310 110 V224 H402 M488 224 H580':
      'M310 110 H331 M417 110 H473 M559 110 H580');
    show('cir-j1',parallel);show('cir-j2',parallel);
    move('cir-b1',parallel?402:331,96);move('cir-b2',parallel?402:473,parallel?210:96);
    move('cir-t1',parallel?445:374,79);move('cir-t2',parallel?445:516,parallel?193:79);
    draw('cir-vwire','M'+x+' 110 V179 M'+x+' 221 V289');
    dot('cir-j3',x,110);dot('cir-j4',x,289);dot('cir-m-v',x,200);move('cir-mv-t',x,206);
    draw('cir-u-bar','M61 343 H'+(61+334*terminal/emf).toFixed(3));
    txt('cir-u-lbl','U/E = '+num(100*terminal/emf,1)+'%');
    txt('cir-source','E = '+num(emf,2)+' V');
    txt('cir-k-r',num(load,3)+' Ω');txt('cir-k-i',num(I,4)+' A');txt('cir-k-u',num(U,4)+' V');
    txt('cir-req',say('含表外阻 ','External ')+num(outside,4)+' Ω');
    txt('cir-i',say('电源总电流 ','From source ')+num(total,4)+' A');
    txt('cir-u',say('路端电压 ','Terminal voltage ')+num(terminal,4)+' V');
    var note=say('理想电表','Ideal meters'),result=say('两表示数之比等于负载电阻','Meter ratio equals load resistance');
    if(mode==='outer'||mode==='inner'){
      note=before?say('内接，电流表分压','Includes ammeter drop'):say('外接，电压表分流','Includes voltmeter current');
      result='R = '+num(U/I,4)+' Ω '+(before?say('偏大','high'):say('偏小','low'));
    }else if(!ideal){
      var factor=1/(1+r*gV);
      note=before?say('电压表跨电源','V across source'):say('电压表跨负载','V across load');
      result='E = '+num(before?emf*factor:emf,5)+' V | r = '+num(before?r*factor:r+RA,5)+' Ω '+
        (before?say('均偏小','both low'):say('电动势准确，内阻偏大','correct EMF, high resistance'));
    }
    txt('cir-bias',result);txt('cir-svg-note',note);
  }
  listen('cir-mode',function(){parallel=!parallel;render();});
  controls('cir-r1 cir-r2 cir-e cir-r ac-u ac-n ac-r ac-p g-span g-err','cir-reset',render,function(){
    panels.reset();meter.reset();wiring.reset();rules.reset();parallel=true;initial=true;
  });
"""
    return _experiment(
        _LAB_TERMS,
        params,
        register="blueprint",
        title="直流电路、交流与量具",
        subtitle="请选择直流、交流或量具。各实验独立，读数只用于演示。",
        body_html=body,
        script_js=js,
    )


def _build_phys_conveyor_plank(params: dict[str, Any]) -> str:
    v0 = _safe_float(params.get("v0", 0.0), 0.0, lo=0.0, hi=10.0)
    vb = _safe_float(params.get("vb", 6.0), 6.0, lo=2.0, hi=10.0)
    mu = _safe_float(params.get("mu", 0.2), 0.2, lo=0.1, hi=0.5)
    length = _safe_float(params.get("L", 10.0), 10.0, lo=2.0, hi=15.0)
    body = f"""<section class="ctrl-bar">
  <label for="cp-v0">物块初速 <i>v</i><sub>0</sub>: <strong id="cp-v0v">{v0:.1f} m/s</strong>
    <input class="lk-slider" id="cp-v0" type="range" min="0" max="10" step="any" value="{v0}" aria-label="调整物块初速">
  </label>
  <label for="cp-vb">传送带速 <i>v</i><sub>带</sub>: <strong id="cp-vbv">{vb:.1f} m/s</strong>
    <input class="lk-slider" id="cp-vb" type="range" min="2" max="10" step="any" value="{vb}" aria-label="调整传送带速度">
  </label>
  <label for="cp-mu">摩擦因数 &mu;: <strong id="cp-muv">{mu:.2f}</strong>
    <input class="lk-slider" id="cp-mu" type="range" min="10" max="50" step="any" value="{mu * 100}" aria-label="调整动摩擦因数">
  </label>
  <label for="cp-len">带长 <i>L</i>: <strong id="cp-lv">{length:.1f} m</strong>
    <input class="lk-slider" id="cp-len" type="range" min="2" max="15" step="any" value="{length}" aria-label="调整传送带长度">
  </label>
  <button type="button" id="cp-rev" aria-pressed="false">反向传送</button>
  <label for="cp-p">过程进度 <strong id="cp-pv">100%</strong>
    <input class="lk-slider" id="cp-p" type="range" min="0" max="100" value="100" aria-label="沿全程改变观察时刻"></label>
  <button type="button" id="cp-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>滑动阶段</span><strong id="cp-k-t">3.00 s</strong></div>
  <div class="lk-kpi"><span>总相对滑程</span><strong id="cp-k-ds">9.00 m</strong></div>
  <div class="lk-kpi"><span>总生热</span><strong id="cp-k-q">18.0 J</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="水平传送带和有向速度随时间变化图">
      <title>传送带滑动过程</title>
      <desc>蓝线是带速，橙线是物块速度。观察竖线随进度变化时两线之间的面积。</desc>
      {_defs_4layer("cp")}
      <rect x="0" y="0" width="640" height="400" fill="url(#cp-dots)"></rect>
      <g data-s="1">
        <rect x="64" y="61" width="512" height="23" rx="11" fill="var(--surface)" stroke="var(--text)" stroke-width="2.2"></rect>
        <path id="cp-belt" d="M76 72 H564" stroke="var(--info)" stroke-width="5" stroke-dasharray="20 12"></path>
        <rect id="cp-blk" x="544" y="31" width="40" height="30" rx="4" fill="var(--surface)" stroke="var(--accent)" stroke-width="2.4"></rect>
        <line id="cp-arrow" x1="283" y1="101" x2="355" y2="101" stroke="var(--info)" stroke-width="2.6" marker-end="url(#cp-ah-info)"></line>
      </g>
      <g data-s="2" data-ref="vt">
        <line x1="76" y1="251" x2="577" y2="251" stroke="var(--text)" stroke-width="2" marker-end="url(#cp-ah-txt)"></line>
        <line x1="76" y1="350" x2="76" y2="151" stroke="var(--text)" stroke-width="2" marker-end="url(#cp-ah-txt)"></line>
        <polygon id="cp-area" points="76,197 515,197 76,251" fill="url(#cp-g-acc)"></polygon>
        <line id="cp-vb-line" x1="76" y1="197" x2="556" y2="197" stroke="var(--info)" stroke-width="3"></line>
        <polyline id="cp-v0-line" points="76,251 515,197 556,197" fill="none" stroke="var(--accent)" stroke-width="2.8"></polyline>
        <line id="cp-scratch" x1="556" y1="156" x2="556" y2="346" stroke="var(--text-dim)" stroke-width="1.8" stroke-dasharray="4 5"></line>
        <circle id="cp-eq-pt" cx="515" cy="197" r="5" fill="var(--accent)"></circle>
        <circle id="cp-now" cx="556" cy="197" r="4" fill="var(--ok)"></circle>
        <text class="t" x="587" y="257">t/s</text>
        <text class="ts" x="12" y="146">v/(m/s)</text>
        <text class="ts" x="57" y="256" text-anchor="end">0</text>
        <text class="ts" x="57" y="166" text-anchor="end">10</text>
        <text class="ts" x="57" y="345" text-anchor="end">−10</text>
      </g>
      <g data-s="3">
        <text class="th" id="cp-note" x="320" y="133" text-anchor="middle">滑动结束或到达端点</text>
        <text class="ts" id="cp-total" x="320" y="379" text-anchor="middle">全程时间</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>向右为正。橙线表示物块速度，蓝线表示带速。着色面积表示截至当前的相对滑程，带面重复接触也要累计。</figcaption>
  <ol class="ve-cap">
    <li>物块视作质点，从左端放上。观察到首次抵达右端或返回左端为止，恰在右端停下也停止计时。</li>
    <li>先比较共速与到边界的时刻。反向运行时，物块可能先向右减速再向左加速。共速后无其他水平作用，摩擦力为零。</li>
    <li>生热用滑动摩擦力大小乘相对滑程。对物块做功用力沿水平轴的分量乘滑动阶段的有向对地位移。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="cp-teq">时刻和位置</span>
  <span class="pill" id="cp-q">累计热量</span>
</div>"""
    js = """
  var rev=false;
  function render(){
    var u=val('cp-v0'),b=(rev?-1:1)*val('cp-vb'),L=val('cp-len'),mu=val('cp-mu')/100;
    var f=10*mu,a=Math.sign(b-u)*f,eq=Math.abs(b-u)/f,disc=u*u+2*a*L;
    var reachesRight=disc>=-1e-10;
    var end=reachesRight?2*L/(u+Math.sqrt(Math.max(0,disc))):-2*u/a;
    var slip=Math.min(end,eq),meets=eq<=end+1e-9,xs=slip*(u+0.5*a*slip),vs=u+a*slip;
    var T=slip+(meets?Math.max(0,((b>0?L:0)-xs)/b):0),ds=Math.abs(b*slip-xs);
    var t=T*val('cp-p')/100,h=Math.min(t,slip),v=u+a*h,x=h*(u+0.5*a*h)+v*(t-h);
    var d=Math.abs(b*t-x),work=0.5*a*(u+v)*h;
    txt('cp-v0v',num(u,3)+' m/s');txt('cp-vbv',num(b,3)+' m/s');
    txt('cp-muv',num(mu,4));txt('cp-lv',num(L,3)+' m');txt('cp-pv',val('cp-p')+'%');
    txt('cp-k-t',num(slip,3)+' s');txt('cp-k-ds',num(ds,3)+' m');txt('cp-k-q',num(f*ds,3)+' J');
    txt('cp-teq','t = '+num(t,3)+' s | x = '+num(x,3)+' m | v = '+num(v,3)+' m/s');
    txt('cp-q',say('滑程 ','Slip ')+num(d,3)+' m | Q = '+num(f*d,3)+' J | '+say('对块做功 ','Work on block ')+num(work,3)+' J');
    var event=!meets?say('到端点时仍在滑动','Still slipping at edge'):
      eq===0?say('始终共速','Matched throughout'):
      T-slip<1e-9?say('恰在端点共速','Matches at edge'):say('先共速再匀速','Matches then coasts');
    txt('cp-note',T===0?say('刚放上就到达左边界','At left edge immediately'):event);
    txt('cp-total',(b>0||(reachesRight&&end<=slip)?say('到右端','Right edge'):say('回到左端','Left edge'))+'   T = '+num(T,3)+' s');
    function X(time){return T>0?76+480*time/T:76;}
    function Y(speed){return 251-9*speed;}
    var y=Y(b),xt=X(t);
    attrs('cp-blk',{x:56+488*x/L});attrs('cp-belt',{'stroke-dashoffset':-488*b*t/L});
    ln('cp-arrow',320-5*b,101,320+5*b,101);ln('cp-scratch',xt,156,xt,346);
    ln('cp-vb-line',76,y,X(T),y);
    attrs('cp-v0-line',{points:[pt(76,Y(u)),pt(X(slip),Y(vs)),pt(X(T),Y(vs))].join(' ')});
    attrs('cp-area',{points:[pt(76,y),pt(X(h),y),pt(X(h),Y(v)),pt(76,Y(u))].join(' ')});
    dot('cp-now',xt,Y(v));dot('cp-eq-pt',X(slip),y);show('cp-eq-pt',meets);
    toggle('cp-rev',rev);
  }
  listen('cp-rev',function(){rev=!rev;render();});
  controls('cp-v0 cp-vb cp-mu cp-len cp-p','cp-reset',render,function(){rev=false;});
"""
    return _experiment(
        _LAB_TERMS,
        params,
        register="instrument",
        title="水平传送带的相对滑程与生热",
        subtitle="物块质量 1 kg，重力加速度取 10 m/s²。调节恒定带速，拖动进度观察到达端点前的运动。",
        body_html=body,
        script_js=js,
    )


def _build_phys_projectile_circle(params: dict[str, Any]) -> str:
    mode = _safe_str(params.get("mode"), "proj")
    if mode not in ("proj", "rope", "rod", "orbit"):
        mode = "proj"
    v0 = _safe_float(params.get("v0", 8.0), 8.0, lo=2.0, hi=16.0)
    hr = _safe_float(params.get("h_or_r", 2.0), 2.0, lo=1.0, hi=5.0)
    seg_mode = _seg_group(
        "pc-mode",
        "切换平抛圆周与卫星变轨模型",
        [
            ("proj", "平抛"),
            ("rope", "轻绳"),
            ("rod", "轻杆"),
            ("orbit", "卫星变轨"),
        ],
        mode,
    )
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  <label for="pc-v"><span id="pc-vlbl">初速</span> <strong id="pc-vv">{v0:g} m/s</strong>
    <input class="lk-slider" id="pc-v" type="range" min="2" max="16" step="any" value="{v0}" aria-label="调整速率"></label>
  <label for="pc-hr"><span id="pc-hlbl">高度</span> <strong id="pc-hrv">{hr:g} m</strong>
    <input class="lk-slider" id="pc-hr" type="range" min="1" max="5" step="any" value="{hr}" aria-label="调整高度或半径"></label>
  <label id="pc-orbit-ctrl" for="pc-ratio">外内半径比 <strong id="pc-ratiov">2</strong>
    <input class="lk-slider" id="pc-ratio" type="range" min="1" max="4" step="0.01" value="2" aria-label="调整外内轨道半径比"></label>
  <button type="button" id="pc-limit">取 √(gR)</button>
  <button type="button" id="pc-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>当前模型</span><strong id="pc-k-m">平抛</strong></div>
  <div class="lk-kpi"><span id="pc-k-vlbl">落地速率</span><strong id="pc-k-v">v</strong></div>
  <div class="lk-kpi"><span id="pc-k-clbl">飞行时间</span><strong id="pc-k-c">t</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="平抛偏向角、竖直圆周和圆轨道间转移">
      <title>观察速度与受力的几何关系</title>
      <desc>平抛时比较速度与位移斜率。绳杆只标约束力方向。椭圆转移中标出两次切向点火。</desc>
      {_defs_4layer("pc")}
      <defs><clipPath id="pc-plot-clip"><rect x="10" y="8" width="620" height="384"/></clipPath></defs>
      <rect width="640" height="400" fill="url(#pc-dots)"></rect>
      <g clip-path="url(#pc-plot-clip)">
        <g id="pc-g-proj" data-s="1">
          <path d="M45 313 H596" stroke="var(--text)" stroke-width="2"></path>
          <line id="pc-horiz" stroke="var(--text)" stroke-dasharray="4 4"></line>
          <path id="pc-parab" d="M88 92 Q278 92 468 313" stroke="var(--text)" stroke-width="3" fill="none"></path>
          <line id="pc-disp" stroke="var(--info)" stroke-dasharray="6 3" stroke-width="2.5"></line>
          <line id="pc-vback" stroke="var(--accent)" stroke-dasharray="5 3" stroke-width="2.5"></line>
          <path id="pc-vend" stroke="var(--accent)" stroke-width="3" marker-end="url(#pc-ah-acc)"></path>
          <circle id="pc-mid" cx="278" cy="92" r="5" fill="var(--accent)"></circle>
          <text class="ve-el" id="pc-mid-lbl" x="278" y="90" text-anchor="middle">x/2</text>
          <text class="th" x="320" y="61" text-anchor="middle">tan θ = 2 tan α</text>
        </g>
        <g id="pc-g-circ" data-s="2" style="display:none">
          <circle id="pc-track" cx="320" cy="213" r="104" fill="none" stroke="var(--text)" stroke-width="2.4"></circle>
          <line id="pc-link" x1="320" y1="109" x2="320" y2="213" stroke="var(--info)" stroke-width="3"></line>
          <circle cx="320" cy="213" r="5" fill="var(--text)"></circle>
          <circle cx="320" cy="109" r="8" fill="var(--accent)"></circle>
          <line id="pc-fvec" x1="320" y1="109" x2="320" y2="168" stroke="var(--accent)" stroke-width="3" marker-end="url(#pc-ah-acc)"></line>
          <path id="pc-vcirc" stroke="var(--info)" stroke-width="3" marker-end="url(#pc-ah-info)"></path>
          <text class="ve-el" id="pc-flbl" x="320" y="351" text-anchor="middle">杆力或绳力</text>
          <text class="ts" id="pc-circ-st" x="320" y="380" text-anchor="middle">向下取正</text>
        </g>
        <g id="pc-g-orb" data-s="3" style="display:none">
          <circle cx="320" cy="187" r="12" fill="var(--text)"></circle>
          <circle id="pc-low" cx="320" cy="187" r="71" fill="none" stroke="var(--info)" stroke-width="2.5"></circle>
          <circle id="pc-high" cx="320" cy="187" r="142" fill="none" stroke="var(--text)" stroke-width="2"></circle>
          <ellipse id="pc-transfer" cx="355.5" cy="187" rx="106.5" ry="100.41" fill="none" stroke="var(--accent)" stroke-dasharray="6 4" stroke-width="3"></ellipse>
          <path id="pc-burn1" stroke="var(--accent)" stroke-width="3" marker-end="url(#pc-ah-acc)"></path>
          <path id="pc-burn2" stroke="var(--accent)" stroke-width="3" marker-end="url(#pc-ah-acc)"></path>
          <text class="th" id="pc-orb-st" x="320" y="27" text-anchor="middle">两次顺行点火</text>
        </g>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span><span id="pc-caption">平抛图中速度与水平线的夹角为 θ，位移与水平线的夹角为 α。</span></figcaption>
  <ol class="ve-cap">
    <li>平抛忽略空气阻力。水平匀速，竖直从静止自由下落。把落地速度反向延长，它在初始高度处通过水平位移的中点。</li>
    <li>质量取 1 kg。最高点向下为正，重力和约束力之和提供向心力。轻绳只能拉，刚性轻杆能推能拉。杆端能在最高点静止，恰好静止不会自行越过。</li>
    <li>点质量引力场中，两共面同向圆轨道用半椭圆连接。用内轨速率和半径指定引力参数，保持两者不变再调外轨。较高圆轨道的速率更小，周期更长。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="pc-out1">运动参数</span>
  <span class="pill" id="pc-out2">边界条件</span>
</div>"""
    js = """
  var modes=segment('pc-mode',render);
  function render(){
    var md=modes.value(),proj=md==='proj',orb=md==='orbit',circ=!proj&&!orb,rope=md==='rope';
    show('pc-g-proj',proj);show('pc-g-circ',circ);show('pc-g-orb',orb);
    show('pc-limit',circ);show('pc-orbit-ctrl',orb);
    by('pc-v').min=circ?'0':'2';
    if(!circ&&val('pc-v')<2)by('pc-v').value=2;
    var v=val('pc-v'),R=val('pc-hr'),k=val('pc-ratio'),c=Math.sqrt(10*R);
    txt('pc-vlbl',proj?say('初速','Launch speed'):orb?say('内轨速率','Inner speed'):say('顶点速率','Top speed'));
    txt('pc-hlbl',proj?say('高度','Height'):orb?say('内轨半径','Inner radius'):say('半径','Radius'));
    txt('pc-vv',num(v,3)+' m/s');txt('pc-hrv',num(R,3)+' m');txt('pc-ratiov',num(k,2));
    txt('pc-k-m',proj?say('平抛','Projectile'):orb?say('变轨','Transfer'):rope?say('轻绳','String'):say('轻杆','Rod'));
    if(proj){
      var t=Math.sqrt(R/5),x=v*t,w=10*t,scale=Math.min(430/x,210/R);
      var X=88+x*scale,Y=313-R*scale,M=(X+88)/2;
      draw('pc-parab','M'+pt(88,Y)+' Q'+pt(M,Y)+' '+pt(X,313));
      ln('pc-horiz',88,Y,X,Y);ln('pc-disp',88,Y,X,313);ln('pc-vback',M,Y,X,313);
      arr('pc-vend',X,313,64*v/Math.hypot(w,v),64*w/Math.hypot(w,v));
      dot('pc-mid',M,Y);move('pc-mid-lbl',M,Y-15);
      txt('pc-k-vlbl',say('落地速率','Impact speed'));txt('pc-k-v',num(Math.hypot(v,w),3)+' m/s');
      txt('pc-k-clbl',say('飞行时间','Flight time'));txt('pc-k-c',num(t,3)+' s');
      txt('pc-out1','x = '+num(x,3)+' m | x/2 = '+num(x/2,3)+' m');
      txt('pc-out2','tan θ = '+num(w/v,4)+' | tan α = '+num(R/x,4));
      txt('pc-caption',say('橙色落地速度、蓝色位移与水平线的夹角分别为 θ、α。两轴等比例。','The orange impact velocity makes angle θ and the blue displacement makes α with the horizontal. Both axes have the same scale.'));
    }else if(circ){
      var raw=v*v/R-10,F=Math.abs(raw)<1e-9?0:raw,slack=rope&&F<0;
      show('pc-link',!slack);show('pc-fvec',!slack&&F!==0);
      attrs('pc-track',{'stroke-dasharray':slack?'4 5':'none'});
      attrs('pc-fvec',{y2:109+Math.sign(F)*69});
      arr('pc-vcirc',320,109,v*11,0);
      txt('pc-flbl',slack?say('绳松弛，拉力为零','Slack string, zero tension'):
        F===0?say('此时约束力为零','Zero constraint force'):F>0?say('向下拉','Downward pull'):say('向上推','Upward push'));
      txt('pc-circ-st',slack?say('无法维持圆轨道','Cannot follow circle'):
        v===0?say('顶点静止平衡','Static equilibrium at top'):say('顶点向下取正','Down is positive at top'));
      txt('pc-k-vlbl',say('约束力','Constraint force'));txt('pc-k-v',num(slack?0:F,4)+' N');
      txt('pc-k-clbl','√(gR)');txt('pc-k-c',num(c,4)+' m/s');
      txt('pc-out1',say('圆周所需向心力 ','Required radial force ')+num(v*v/R,4)+' N');
      txt('pc-out2',slack?say('重力超过所需向心力，不能用负张力补足。','Gravity exceeds the required force. A string cannot push.'):
        say('向下合力 ','Net downward force ')+'10 N + ('+num(F,4)+' N)');
      txt('pc-caption',say('蓝箭头表示顶点速度，橙箭头只标绳或杆对球的力的方向。虚线圆表示假设轨道。','Blue shows velocity. Orange shows only the direction of the force from the rod or string. A dashed circle is hypothetical.'));
    }else{
      var r=142/k,hi=v/Math.sqrt(k),vp=v*Math.sqrt(2*k/(1+k)),va=vp/k;
      attrs('pc-low',{r:r});attrs('pc-transfer',{cx:320+(142-r)/2,rx:(142+r)/2,ry:Math.sqrt(142*r)});
      show('pc-transfer',k>1);
      arr('pc-burn1',320-r,187,0,k>1?-72:0);arr('pc-burn2',462,187,0,k>1?72:0);
      txt('pc-orb-st',k>1?say('两次顺行点火','Two prograde burns'):say('同轨，无须点火','Same orbit, no burn'));
      txt('pc-k-vlbl',say('外轨速率','Outer speed'));txt('pc-k-v',num(hi,4)+' m/s');
      txt('pc-k-clbl',say('外内周期比','Period ratio'));txt('pc-k-c',num(k*Math.sqrt(k),4));
      txt('pc-out1','GM = '+num(R*v*v,4)+' m³/s² | '+say('外轨半径 ','Outer radius ')+num(R*k,4)+' m');
      txt('pc-out2','Δv₁ = '+num(vp-v,5)+' m/s | Δv₂ = '+num(hi-va,5)+' m/s');
      txt('pc-caption',say('蓝圈是内轨。沿虚线椭圆的上半段转移，橙箭头只标点火加速方向。','Start from the blue inner circle and follow the upper half of the dashed ellipse. Orange arrows indicate burn directions only.'));
    }
  }
  listen('pc-limit',function(){by('pc-v').value=Math.sqrt(10*val('pc-hr'));render();});
  controls('pc-v pc-hr pc-ratio','pc-reset',render,modes.reset);
"""
    return _experiment(
        _LAB_TERMS,
        params,
        register="blueprint",
        title="平抛、竖直圆周与卫星变轨",
        subtitle="平抛和绳杆模型取 g = 10 m/s²。变轨模型单独用引力定律。",
        body_html=body,
        script_js=js,
    )


def _build_phys_collision_mom_energy(params: dict[str, Any]) -> str:
    m1 = _safe_float(params.get("m1", 4.0), 4.0, lo=1.0, hi=8.0)
    m2 = _safe_float(params.get("m2", 2.0), 2.0, lo=1.0, hi=8.0)
    v1 = _safe_float(params.get("v1", 6.0), 6.0, lo=1.0, hi=8.0)
    v2 = _safe_float(params.get("v2", 0.0), 0.0, lo=-6.0, hi=4.0)
    e_rest = _safe_float(params.get("e", 1.0), 1.0, lo=0.0, hi=1.0)
    body = f"""<section class="ctrl-bar">
  <label for="cm-m1">质量 <i class="lk-var">m</i><sub>1</sub>: <strong id="cm-m1v">{m1:g} kg</strong>
    <input id="cm-m1" class="lk-slider" type="range" step="any" min="1" max="8" value="{m1:g}" aria-label="调整质量 m1">
  </label>
  <label for="cm-m2">质量 <i class="lk-var">m</i><sub>2</sub>: <strong id="cm-m2v">{m2:g} kg</strong>
    <input id="cm-m2" class="lk-slider" type="range" step="any" min="1" max="8" value="{m2:g}" aria-label="调整质量 m2">
  </label>
  <label for="cm-v1">初速 <i class="lk-var">v</i><sub>1</sub>: <strong id="cm-v1v">{v1:g} m/s</strong>
    <input id="cm-v1" class="lk-slider" type="range" step="any" min="1" max="8" value="{v1:g}" aria-label="调整初速 v1">
  </label>
  <label for="cm-v2">初速 <i class="lk-var">v</i><sub>2</sub>: <strong id="cm-v2v">{v2:g} m/s</strong>
    <input id="cm-v2" class="lk-slider" type="range" step="any" min="-6" max="4" value="{v2:g}" aria-label="调整初速 v2">
  </label>
  <label for="cm-e">恢复系数 <i class="lk-var">e</i>: <strong id="cm-ev">{e_rest:.2f}</strong>
    <input id="cm-e" class="lk-slider" type="range" step="any" min="0" max="100" value="{e_rest * 100:g}" aria-label="调整碰撞恢复系数 e">
  </label>
  <button type="button" id="cm-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span id="cm-result">末速度</span><strong id="cm-vout">m/s</strong></div>
  <div class="lk-kpi"><span>总动能减少量</span><strong id="cm-eout">J</strong></div>
  <div class="lk-kpi"><span>物体二所受冲量</span><strong id="cm-imp">N·s</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="正碰前后速度、总动量和动能对比">
      <title>气垫导轨上两个滑块的速度变化</title>
      <desc>对照两行速度箭头，再比较动量条的方向和长度。最下方两行动能条等比例。</desc>
      {_defs_4layer("pcme")}
      <rect width="640" height="400" fill="url(#pcme-dots)"/>
      <g data-s="1">
        <path d="M116 79 H597 M116 158 H597" stroke="var(--text)" stroke-width="2"></path>
        <rect id="cm-c1" x="191" y="47" width="46" height="32" rx="4" fill="url(#pcme-g-info)" stroke="var(--info)" stroke-width="2"/>
        <text class="th" id="cm-c1-t" x="214" y="69" text-anchor="middle">1</text>
        <line id="cm-va1" x1="214" y1="30" x2="278" y2="30" stroke="var(--info)" stroke-width="2.6" marker-end="url(#pcme-ah-info)"/>
        <rect id="cm-c2" x="409" y="47" width="46" height="32" rx="4" fill="url(#pcme-g-acc)" stroke="var(--accent)" stroke-width="2"/>
        <text class="th" id="cm-c2-t" x="432" y="69" text-anchor="middle">2</text>
        <line id="cm-va2" x1="432" y1="30" x2="496" y2="30" stroke="var(--accent)" stroke-width="2.6" marker-end="url(#pcme-ah-acc)"/>
        <rect id="cm-c1p" x="191" y="126" width="46" height="32" rx="4" fill="url(#pcme-g-info)" stroke="var(--info)" stroke-width="2"/>
        <text class="th" id="cm-c1p-t" x="214" y="148" text-anchor="middle">1</text>
        <line id="cm-vp1" x1="214" y1="109" x2="278" y2="109" stroke="var(--info)" stroke-width="2.6" marker-end="url(#pcme-ah-info)"/>
        <rect id="cm-c2p" x="409" y="126" width="46" height="32" rx="4" fill="url(#pcme-g-acc)" stroke="var(--accent)" stroke-width="2"/>
        <text class="th" id="cm-c2p-t" x="432" y="148" text-anchor="middle">2</text>
        <line id="cm-vp2" x1="432" y1="109" x2="496" y2="109" stroke="var(--accent)" stroke-width="2.6" marker-end="url(#pcme-ah-acc)"/>
        <text class="ts" x="23" y="69">初始</text>
        <text id="cm-after" class="ts" x="23" y="148">碰后</text>
      </g>
      <g data-s="2">
        <line x1="310" y1="177" x2="310" y2="238" stroke="var(--text)" stroke-dasharray="4 4"/>
        <text class="ts" x="24" y="196">p</text>
        <text class="ts" x="24" y="229">p′</text>
        <rect id="cm-pbar1" x="310" y="181" width="48" height="18" rx="3" fill="var(--info)"/>
        <rect id="cm-pbar2" x="310" y="214" width="48" height="18" rx="3" fill="var(--accent)"/>
        <text class="ve-el" id="cm-ptot-lbl" x="320" y="259" text-anchor="middle">p = p′</text>
      </g>
      <g data-s="3" data-ref="energy">
        <text class="ts" x="24" y="296">K</text>
        <rect id="cm-ek0" x="126" y="281" width="450" height="20" rx="3" fill="var(--info)"/>
        <text class="ts" x="24" y="333">K′ + Δ</text>
        <rect id="cm-ek1" x="126" y="318" width="450" height="20" rx="3" fill="var(--ok)"/>
        <rect id="cm-qloss" x="576" y="318" width="0" height="20" rx="3" fill="var(--risk)"/>
        <text class="th" id="cm-svg-st" x="320" y="378" text-anchor="middle">碰撞类型</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>向右为正。滑块分栏比较速度，不标实际间距。动量条从虚线零点起算。绿色是末动能，红色是减少量 Δ。</figcaption>
  <ol class="ve-cap">
    <li>初始时 1 在 2 左侧，两者有间距。只有 1 的速度大于 2，距离才会缩短。否则没有碰撞冲量。</li>
    <li>取两滑块为系统，水平外力冲量忽略不计。动量守恒。正碰后的分离速率等于接近速率乘恢复系数 e。</li>
    <li>固定初态，e 为 1 时动能守恒，e 为 0 时两者共速，动能损失最大。第二个滑块初始静止且弹性正碰时，较轻的第一个滑块会反弹。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="cm-energies">初末动能</span>
  <span class="pill" id="cm-rel">相对运动</span>
</div>"""
    js = """
  function render(){
    var m=val('cm-m1'),n=val('cm-m2'),u=val('cm-v1'),w=val('cm-v2'),e=val('cm-e')/100;
    var hit=u>w,J=hit?(1+e)*(u-w)*m*n/(m+n):0,v=u-J/m,z=w+J/n;
    var p=m*u+n*w,k=(m*u*u+n*w*w)/2,q=0.5*J*(1-e)*(u-w),last=Math.max(0,k-q);
    txt('cm-m1v',num(m,3)+' kg');txt('cm-m2v',num(n,3)+' kg');txt('cm-ev',num(e,4));
    txt('cm-v1v',num(u,3)+' m/s');txt('cm-v2v',num(w,3)+' m/s');
    txt('cm-after',hit?say('碰后','After'):say('以后','Later'));
    txt('cm-result',hit?say('碰后速度','Final velocities'):say('保持原速','No change'));
    txt('cm-vout',num(v,4)+', '+num(z,4)+' m/s');
    txt('cm-eout',num(q,4)+' J');txt('cm-imp',num(J,4)+' N·s');
    txt('cm-ptot-lbl','p = p′ = '+num(p,3)+' kg·m/s');
    txt('cm-energies','K = '+num(k,4)+' J | K′ = '+num(last,4)+' J');
    txt('cm-rel',hit?say('接近速率 ','Approach ')+num(u-w,3)+say(' m/s | 分离速率 ',' m/s | Separation ')+num(z-v,3)+' m/s':
      u===w?say('间距不变','Gap constant'):say('间距增大','Gap increasing'));
    txt('cm-svg-st',!hit?say('不会相撞，e 不起作用','No collision, e unused'):
      e===0?say('完全非弹性碰撞','Perfectly inelastic'):e===1?say('弹性碰撞','Elastic'):say('非弹性碰撞','Inelastic'));
    function cart(id,x,mass,arrow,speed,y){
      var width=34+mass*4;
      attrs(id,{x:x-width/2,width:width});
      ln(arrow,x,y,x+7*speed,y);show(arrow,Math.abs(speed)>1e-9);
    }
    cart('cm-c1',214,m,'cm-va1',u,30);cart('cm-c2',432,n,'cm-va2',w,30);
    cart('cm-c1p',214,m,'cm-vp1',v,109);cart('cm-c2p',432,n,'cm-vp2',z,109);
    function bar(id,P){attrs(id,{x:310+Math.min(0,2.7*P),width:2.7*Math.abs(P)});}
    bar('cm-pbar1',p);bar('cm-pbar2',m*v+n*z);
    attrs('cm-ek1',{width:450*last/k});attrs('cm-qloss',{x:126+450*last/k,width:450*q/k});
  }
  controls('cm-m1 cm-m2 cm-v1 cm-v2 cm-e','cm-reset',render);
"""
    return _experiment(
        _LAB_TERMS,
        params,
        register="instrument",
        title="一维正碰中的动量和动能",
        subtitle="假设水平导轨足够长，滑块间有初始间距。先判断能否相撞，再比较速度和动能。",
        body_html=body,
        script_js=js,
    )
