"""Shared numerical routines, authored bilingual labels and controls for probability labs."""

from __future__ import annotations

import json
from typing import Any


def _lab(script: str) -> str:
    """Use the same control state on first draw, updates and a KC reset."""
    return (
        r"""(function(){
const el = id => document.getElementById(id);
const number = id => Number(el(id).value);
const text = (id,t) => { el(id).textContent=t; };
const set = (id,attrs) => {
  for (const key in attrs) el(id).setAttribute(key,String(attrs[key]));
};
const fmt = (v,n=2) => (Math.abs(v)*Math.pow(10,n)<.5 ? 0 : v).toFixed(n);
const selected = {};
function bind(reset,draw,change,restore){
  const inputs = Array.from(document.querySelectorAll('input'));
  const initial = inputs.map(s=>[s.value,s.checked]);
  const groups = Array.from(document.querySelectorAll('.lk-seg'));
  const buttons = g => Array.from(g.querySelectorAll('button'));
  function pick(g,v){
    selected[g.id]=v;
    for (const b of buttons(g)) b.setAttribute('aria-pressed',String(b.getAttribute('data-val')===v));
  }
  for (const g of groups){
    for (const b of buttons(g)){
      const key=b.getAttribute('data-val');
      if (b.getAttribute('aria-pressed')==='true') selected[g.id]=key;
      b.addEventListener('click',()=>{
        pick(g,key);
        if (change) change(g.id,key);
        draw();
      });
    }
  }
  const start=Object.assign({},selected);
  for (const s of inputs) for (const event of ['input','change']) s.addEventListener(event,draw);
  el(reset).addEventListener('click',()=>{
    inputs.forEach((s,i)=>{
      s.value=initial[i][0];
      if (s.getAttribute('type')==='checkbox') s.checked=initial[i][1];
    });
    for (const g of groups) pick(g,start[g.id]);
    if (restore) restore();
    draw();
  });
  draw();
}
"""
        + script
        + "\n})();"
    )


_DISTRIBUTION_JS = r"""
function logGamma(z){
  const c=[676.5203681218851,-1259.1392167224028,771.32342877765313,-176.61502916214059,
           12.507343278686905,-0.13857109526572,9.98436957801957e-6,1.50563273514931e-7];
  let s=.99999999999980993;
  for (let i=0; i<c.length; i++) s+=c[i]/(z+i);
  const t=z+6.5;
  return .5*Math.log(2*Math.PI)+(z-.5)*Math.log(t)-t+Math.log(s);
}
const safeDen=v=>Math.abs(v)<1e-90 ? 1e-90 : v;
function gammaTail(a,x){
  if (x<=0) return 1;
  const scale=Math.exp(a*Math.log(x)-x-logGamma(a));
  if (x<a+1){
    let term=1/a, sum=term;
    for (let n=1; n<160; n++){
      term*=x/(a+n);
      sum+=term;
      if (term<sum*1e-16) break;
    }
    return 1-sum*scale;
  }
  let b=x+1-a,c=1e90,d=1/b,h=d;
  for (let n=1; n<160; n++){
    const t=n*(a-n);
    b+=2;
    d=1/safeDen(b+t*d);
    c=safeDen(b+t/c);
    h*=d*c;
    if (Math.abs(d*c-1)<1e-15) break;
  }
  return h*scale;
}
function betaCDF(a,b,x){
  if (x<=0) return 0;
  if (x>=1) return 1;
  if (x>(a+1)/(a+b+2)) return 1-betaCDFdirect(b,a,1-x);
  return betaCDFdirect(a,b,x);
}
function betaCDFdirect(a,b,x){
  const scale=Math.exp(logGamma(a+b)-logGamma(a)-logGamma(b)+a*Math.log(x)+b*Math.log1p(-x));
  let d=1/safeDen(1-(a+b)*x/(a+1)), c=1,h=d;
  for (let k=1; k<160; k++){
    const r=a+2*k;
    for (const t of [k*(b-k)*x/(r*(r-1)),-(a+k)*(a+b+k)*x/(r*(r+1))]){
      d=1/safeDen(1+t*d);
      c=safeDen(1+t/c);
      h*=d*c;
    }
    if (Math.abs(d*c-1)<1e-15) break;
  }
  return scale*h/a;
}
function normal(z){return Math.exp(-z*z/2)/Math.sqrt(2*Math.PI);}
function Phi(z){
  const t=gammaTail(.5,z*z/2)/2;
  return z<0?t:1-t;
}
function inv(cdf,p){
  let lo=-1,hi=1;
  while (cdf(lo)>p) lo*=2;
  while (cdf(hi)<p) hi*=2;
  for (let i=0; i<64; i++){
    const m=(lo+hi)/2;
    if (cdf(m)<p) lo=m;
    else hi=m;
  }
  return (lo+hi)/2;
}
function tcdf(x,k){
  const p=betaCDF(k/2,.5,k/(k+x*x))/2;
  return x<0?p:1-p;
}
"""


# Only known, authored lesson subtitles may supply English text to a kit.
_LESSON_SUBTITLES = {
    "两独立组分别成功 36/100、50/100 次。先用合并比例 0.43 计算双侧 Z 检验，调节显著性水平核对决策。下图另示三组均值 F 检验，不能用来代替比例检验。": "Two independent groups have 36 and 50 successes in 100 trials each. Use the pooled proportion 0.43 for a two-sided Z test and vary the level. The F graph compares three means. It cannot test equality of these two proportions.",
    "先找 D 与阳性事件的重叠面积，再改用全部阳性面积作分母。哪个比值表示阳性者中属于 D 的比例？": "Find the overlap between D and a positive result. Divide by the entire positive area. Which ratio gives the share of positives belonging to D?",
    "从 D 的区域里再取阳性部分。若还要满足第三个条件，下一次相乘的概率应以哪一块区域为条件？": "Restrict D to positive results. If a third condition is imposed, which region must serve as the conditioning event for the next factor?",
    "把阳性区域看作新的样本空间。将其中两种事件的面积都除以同一分母，检查容斥公式为什么仍然成立。": "Use the positive region as a new sample space. Divide the areas of two events inside it by the same total. Why does inclusion–exclusion still hold?",
    "把 D 解读为首次抽红，阳性解读为再次抽红。罐中原有一红一白，每次放回并添两枚同色球。将三项百分比分别调到 50、75、25，比较树的两条路径。": "Let D mean red on draw one and a positive result mean red on draw two. Start with one red and one white, replace and add two matching balls each time. Compare the paths at 50%, 75% and 25%.",
    "竖带 D 与其补集怎样分割全部结果？若分支重叠或遗漏，直接把各支阳性面积相加会怎样？": "How do D and its complement partition the outcomes? What fails if the branches overlap or leave gaps when you sum the positive areas?",
    "将两条路径的联合概率分别写成先验与条件概率的乘积，再核对阳性的总面积。": "Express each joint probability as a prior times a conditional probability. Check their sum against the total area of positive outcomes.",
    "把 D 看成转入一枚红球，阳性看成从新盒抽到红球。两支中红球数是否相同？分别求出条件比例后再加权。": "Interpret D as transferring a red ball and a positive result as a red draw from the receiving box. Find the red fraction in each branch before weighting.",
    "把 D 视作来自第一台机床，阳性视作出现瑕疵。若余下有多台机床，合并成第二支时应如何按产量加权？": "Let D mean production by machine one and a positive result mean a defect. How should output shares weight the defect rates of the remaining machines in the second branch?",
    "若两次检测在给定 D 及其补集时分别条件独立，第一次阳性后的后验可作下一次的先验。否则还需估计哪些条件概率？": "If the tests are conditionally independent both given D and given its complement, the posterior after a positive becomes the next prior. Which probabilities would you need without that assumption?",
    "取 n=9、p=0.4。比较成功次数为 3、4 的概率，核对 (n+1)p 为整数时的两个众数。": "For n=9 and p=0.4, compare the masses at counts 3 and 4. Identify both modes when (n+1)p is an integer.",
    "把泊松均值固定为 3。与成功概率 3/n 的二项分布比较，增大 n 时观察哪些概率趋近。": "Keep the Poisson mean at 3 and compare with a binomial law of success probability 3/n. Which masses approach each other as n grows?",
    "选择伯努利总体。T 为从 1 起计的首次成功次数。让 n 增加 1，比较相邻尾概率的比值。": "Choose Bernoulli trials. T counts trials to the first success, starting at 1. Compare the ratio of successive tail probabilities.",
    "保持伯努利总体。用相邻两项尾概率之差核对下方的首次成功概率。": "Keep Bernoulli trials selected. Compute the mass of the first success time by differencing consecutive tails.",
    "图为放回抽样的二项模型。若 40 件中有 8 件次品，不放回抽 3 件，全合格概率如何变化？": "The graph assumes replacement. With 8 defective items among 40, how does the chance of three good draws change without replacement?",
    "切片长度乘以联合密度得到边缘密度。它可以超过 1，如何验证整条曲线下的面积？": "Multiply slice length by joint density. The marginal density can exceed 1. How do you verify its total area?",
    "先按梯形面积求常密度，再对边缘密度分段积分求区间概率。": "Normalize by the trapezoid area, then integrate the marginal density piecewise for interval probabilities.",
    "横向切片经过拐点时，边缘密度的表达式怎样改变？据此分段积分得到分布函数。": "How does the marginal density change as the horizontal slice crosses a corner? Integrate the pieces for the CDF.",
    "由右图的密度分段积分得分布函数。累计面积第一次达到一半时，变量取何值？": "Integrate the density on the right. Where does the cumulative area first reach one half?",
    "上图为单位区间上的均匀密度。把区间长度减半，密度应如何调整才保持面积为 1？": "The top plot shows a uniform density on the unit interval. How must its height change when the length is halved to keep area 1?",
    "调节均值与正的标准差。若仿射变换的系数为零，为什么无法再用这里的正态密度表示？": "Vary the mean and positive standard deviation. Why does this density no longer represent the result of an affine transformation with zero slope?",
    "图中单位正方形内密度为 1。改变切片方向，比较两个边缘密度的积分。再改为三角形，解释常数为何变为 2。": "The joint density on the unit square is 1. Integrate each marginal by changing slice direction. Switch to the triangle. Why must the constant now be 2?",
    "用切片穿入与穿出的坐标描述支集。再加上 X+Y≤1，哪一段要保留？": "Read the support from each slice. Which part remains after imposing X+Y≤1?",
    "将三角形内每条竖切片的长度与联合密度 2 相乘。如何用面积比直接求 X≤0.3 的概率？": "Multiply each vertical length by 2. How could an area ratio give the probability of X≤0.3 directly?",
    "先用梯形练习从边界读出切片上下限。若上界换成抛物线，改用横向切片时要怎样求交点？": "Start with the trapezoid. If a parabola replaces the upper edge, how would you find the intersections for horizontal slices?",
    "图上的三角形有界。若改成第一象限中 y 大于 x 的无界区域，为什么常密度不再可行？请给出指数衰减时的竖向积分限。": "The plotted triangle is bounded. Above the diagonal in the entire first quadrant, why would constant density fail? Give the vertical limits for a decaying exponential density.",
    "用左图的联合密度除以右图的正边缘密度，得到竖切片上的条件密度。若切片为空，这个比值还能用吗？": "Divide the joint density by a positive marginal to obtain the conditional density along the vertical slice. What if the slice is empty?",
    "把横坐标固定在梯形底边内部。先读出竖向切片长度，再写出条件均匀密度及其取值范围。": "Fix a horizontal coordinate inside the base of the trapezoid. Use the vertical length to find the conditional uniform density and its support.",
    "给定图中的横坐标，求纵坐标不超过 0.8 的条件概率。先裁剪竖切片，再与完整切片比较。": "At the chosen horizontal coordinate, find the conditional chance of a vertical coordinate at most 0.8. Compare the clipped length with the whole slice.",
    "先沿竖切片写出边缘与条件密度的乘积，再切回横切片，核对另一边缘。": "Recover the joint density as a marginal times a conditional along a vertical slice, then use horizontal slices to check the other marginal.",
    "把单位正方形分成等面积小格。比较每格概率与相应行列边缘之积。换成三角形后哪些格会失去这种性质？": "Partition the square into cells of equal area. Compare cell masses with products of row and column marginals. Which cells violate the identity for a triangle?",
    "图中两个坐标独立。各按是否超过 0.5 记为一位，再补一位表示前两位是否相同。三位两两独立能否推出相互独立？": "Threshold the two independent coordinates at 0.5. Add a bit for whether the two bits agree. Does pairwise independence imply mutual independence here?",
    "图画 X+Y=z。若改成 X−Y=z，直线斜率如何改变？再用直线与正方形的交点定限。": "The graph uses X+Y=z. How does the slope change for X−Y=z? Use the intersections with the square to set the new limits.",
    "图中两个变量都连续。把 X 改成两点变量后，哪两条平移密度应按点概率加权？": "Both variables here are continuous. If X instead takes two values, which two translated densities should be weighted by their masses?",
    "图中两区间长度均为 1。若把其中一个区间加长，斜切线段的有效横向投影何时不再增长？": "Both intervals have length 1. If one is lengthened, where does the horizontal projection of the diagonal section stop increasing?",
    "先从两个单位均匀变量的和看卷积定限。若两者改为正半轴上的指数变量，哪些上限会消失？同率时被积式怎样化简？": "Start with two unit uniforms. Which upper limits disappear for two positive exponential variables? How does the integrand simplify for equal rates?",
    "先在正坐标的三角形内按切片定限。对商事件 Y/X≤z，若另一块支集上 X 为负，乘回 X 时怎样改写不等式？": "Start in the positive triangle. For Y/X≤z, how does the inequality change when multiplying by X on a negative part of the support?",
    "图示独立均匀情形。对一般联合密度，沿和固定的直线求积分时，为何不能总把被积式拆成边缘密度之积？": "Start with independent uniforms. In an integral along a fixed-sum line, why can a general joint density fail to factor into its marginals?",
    "沿切片求坐标范围，再想象改用半径和极角。同样的半径增量在外圈扫过的面积为何更大？": "Translate the slice bounds to radius and angle. Why does the same radial increment sweep more area farther from the origin?",
    "指数样本独立同分布，图上比较不同的率。将联合密度写成乘积再取对数。若存在共同故障原因，哪一步需要重新检查？": "For independent exponential observations, write the joint density as a product and take logs. Which step would need checking if there were a common source of failure?",
    "五点模型的柱高是概率。先利用对称性读均值，再思考若换成对称密度，哪一项求和需要改成积分。": "The five bars show probability masses. Use symmetry to find the mean. For a symmetric density, which sum would become an integral?",
    "柯西预设中，中心与尺度是位置和尺度参数。两边对称截断的积分可能抵消，分别看正负两部分，是否都有限？": "For a Cauchy law, the controls are location and scale. Symmetric truncation may cancel the two sides. Are the positive and negative parts separately integrable?",
    "初始五点均为正。将各点按大小排列，把尾概率在相邻两点间的矩形面积累加，与重心比较。若平移后出现负值，原尾积分公式还够吗？": "All five initial values are positive. Sum the rectangles under the survival function and compare with the balance point. Would this still suffice after shifting some mass below zero?",
    "图中给出了二阶原点矩。把每个取值先平方再按原概率加权，与直接将支点坐标平方相比，差了哪一项？": "Square each value before weighting it by the original mass. What accounts for the difference between this second moment and the squared pivot coordinate?",
    "进入协方差模式，观察二次相依的五点模型。结合两个方差和协方差，判断乘积的期望为何能分解，以及此时能否推出独立。": "Switch to covariance for the quadratic five-point example. Use the covariance to check whether the product expectation factors. Would that establish independence?",
    "把五点解释为需求。固定库存后，逐点取需求与库存的较小值再加权。若将平均需求直接截断，会忽略哪部分风险？": "Read the five values as demand. For fixed stock, cap each value before averaging. Which risk is lost by capping only average demand?",
    "把落在两侧标色区域的取值记 1，其余记 0。检查指示量的加权均值与所标概率的关系。": "Assign 1 to the highlighted tails and 0 elsewhere. Compare the weighted mean of this indicator with the reported probability.",
    "用五点空间练习将一次事件写成示性变量。再分别给每只空盒定义一个示性量，求总数的期望时是否必须知道各盒的联合分布？": "Represent one event by an indicator on the five-point space. Then attach an indicator to each empty bin. Is the joint distribution required to obtain the expected number?",
    "先在五点分布上核对期望和方差。将首次成功计数改成此前失败次数，会使重心和方差各改变多少？": "First check the moments of the five-point law. What happens to location and variance when the trial of first success is replaced by the count of preceding failures?",
    "图中用五点求和说明二阶矩分解。换成均匀、指数或正态密度时，分别该在哪段支集上积分？": "Verify the second moment identity using the five-point sum. On what supports would the corresponding uniform, exponential and normal integrals run?",
    "观察支点两边离差的平方。缩小尺度后，若要使方差恰为零，所有正质量的点最终应在何处？": "Follow the squared deviations about the pivot. As scale shrinks, where must all positive masses end up for variance to be exactly zero?",
    "把横坐标单位改为米，比较标准差与方差的单位。用常数预测这个变量时，哪个常数使均方误差最小？": "Measure the horizontal coordinate in meters. Compare the units of variance and standard deviation. Which constant minimizes mean squared prediction error?",
    "以五点分布为离散分量，再添一支连续分布。计算一、二阶矩时，两种分量的权重应如何进入？": "Take the five-point distribution as one component and add a continuous component. How should the weights enter the first and second moments?",
    "先取中心 0、尺度 1。改变形状，检查均值和方差。标准化本身能否保证形状成为正态？": "With center 0 and scale 1, vary the shape and check the moments. Does standardization alone imply a normal distribution?",
    "图中按正倍数演示伸缩。若取相反数再平移，平方离差会怎样改变？由结果反推原方差时为何要求倍数非零？": "The plotted multiplier is positive. What if you reverse its sign and then translate? When recovering the original variance, why must the multiplier be nonzero?",
    "圆面积表示联合概率。按各点横纵离差之积求加权和。若改为连续联合密度，应在哪里确定积分上下限？": "The disks represent joint masses. Weight the products of centered coordinates. For a continuous law, which boundaries set the integration limits?",
    "选不同的 ρ。把两变量和或差的方差各自展开成四个协方差项。交换两变量的次序会影响哪一项？": "Vary ρ. Expand each variance of a sum or difference into four covariance terms. Which terms change upon swapping the variables?",
    "图中两变量方差相等。把和与差的协方差展开，再判断要额外增加什么分布条件才能由零协方差推出独立。": "Both variances are equal here. Expand the covariance of the sum and the difference. What distributional assumption lets you infer independence from zero covariance?",
    "比较和与差的方差。若再加入第三个变量，展开平方时还需加入哪些交叉项？": "Compare the variances of a sum and a difference. Which additional cross terms would a third variable introduce?",
    "先取两个独立同方差变量，观察和的方差。把和除以二时，为什么需要把方差除以四？再推广到 n 项。": "Start with two independent observations of equal variance. Why does halving the sum divide its variance by four? Extend the argument to n observations.",
    "固定两项的方差相同。调节负相关的强度，用协方差求等权收益的方差。若两项方差不同，等权还一定最优吗？": "With equal variances, adjust the strength of negative correlation. Use covariance to find the variance of an equal-weight return. What if the two variances differ?",
    "图中用标准化坐标。想象把一条轴反向，比较相关系数与协方差的符号。若只改单位但方向不变，哪一个量会变？": "Imagine reversing one standardized axis. Compare the signs of correlation and covariance. Which quantity changes if only the measurement unit changes?",
    "先看五点二次相依模型，横纵变量不独立。再思考若相关系数的绝对值达到 1，所有正质量点应怎样排列。": "The five-point quadratic example is dependent. Where would all positive masses have to lie if the absolute correlation reached 1?",
    "图中为标准化的对称五点分布。先核对奇数阶矩，再与标准正态的四阶矩 3 比较。前两阶矩相同为何还不能认定分布相同？": "The five-point law is symmetric and standardized. Check odd moments and compare the fourth moment with 3 for a standard normal. Why do matching first and second moments leave room for different distributions?",
    "读出两方差与协方差，构造对称矩阵。用两个变量之和与差的方差解释该矩阵两个特征值的符号。": "Build the covariance matrix. Use the variances of the sum and difference to explain the signs of its two eigenvalues.",
    "将马尔可夫不等式用在非负的平方离差上。比较 k 个标准差外的概率与上界。再切换柯西预设，检查缺失的前提。": "Apply Markov's inequality to a nonnegative squared deviation. Compare the tail probability with its bound. Which premise fails for the Cauchy law?",
    "对独立同分布且方差有限的样本，均值的标准差缩为原来的 1/√n。固定容许误差后，如何由图中的 k 反推样本量？": "For iid observations of finite variance, the standard error is scaled by 1/√n. With an error tolerance fixed, how does k determine a sufficient sample size?",
    "用多次重复抽样观察同一 n 下偏差超过阈值的频率。要判断几乎必然收敛，还须追踪哪一种无限样本路径？": "Use repeated samples at fixed n to study how often a deviation exceeds a threshold. What kind of infinite sample path would be needed to assess almost sure convergence?",
    "先观察均值趋近的常数，再把均值平方。若想改取倒数，还要排除哪种极限值？": "Look at the constant around which the means concentrate. What happens under squaring? Which limiting value causes trouble for reciprocals?",
    "这里独立投币的正面概率为 0.3。比较第 n 次前从未成功和第 n 次首次成功的概率。已知此前全败，下一次的成功概率改变了吗？": "Independent tosses have success probability 0.3. Compare no successes before trial n with the first success occurring at n. Does a string of failures change the next probability?",
    "用总体方差除以 n 得到均值方差。对固定正误差套用切比雪夫不等式，为什么上界会趋向零？": "Divide the population variance by n. At a fixed positive tolerance, why does the Chebyshev upper bound for the mean go to zero?",
    "图中各项方差相同。若换成相互独立但方差不同的观测，应把哪些方差相加再除以 n²？": "Here all variances agree. For independent observations of unequal variances, which variances would you sum before dividing by n²?",
    "想象先将每次观测平方再求均值。应用大数定律需要哪个矩有限？切勿把这一步与样本均值平方混淆。": "Imagine averaging squared observations. Which finite moment does the law of large numbers require? Compare this with squaring the sample mean.",
    "先看指数样本均值。若换成一阶绝对矩有限而方差无穷的独立同分布样本，大数定律与图中的标准误公式分别还能否使用？": "Compare the exponential example with iid observations having finite absolute mean and infinite variance. Which survives, the law of large numbers or this standard error formula?",
    "用单位区间均匀抽样，图中均值对应对函数 f(x)=x 的积分估计。若要求平方函数的积分，样本应先怎样变换？": "Under uniform sampling the displayed mean estimates the integral of f(x)=x on the unit interval. For the integral of the square, how would you transform the observations?",
    "图中给出均值标准误。改用总和时，中心和标准差要同时乘以多少？比较两个标准化结果。": "The plot reports the standard error of a mean. How should its center and spread scale for the sum? Compare the two standardized variables.",
    "将总量阈值除以 n 后在均值图上定位。使用正态近似前，检查偏度、样本量和所问尾部。": "Locate a total threshold on the mean scale by dividing by n. Consider skewness, sample size and the requested tail before using a normal approximation.",
    "将图中均值偏差乘以 √n，比较不同样本量下的理论标准差。若遗漏中心化，会多出什么项？": "Multiply the centered mean by √n. Compare theoretical spreads across sample sizes. Which term appears if you forget to center?",
    "增大样本量，一边看均值如何集中，一边用标准误作单位比较形状。两种观察分别对应什么极限定理？": "Increase n and observe concentration of the mean. Then compare shapes in standard error units. Which limit theorem corresponds to each observation?",
    "图中的指数总体偏斜但方差有限。改成独立标准柯西样本时，为什么连标准误都无法照搬？": "The exponential population here is skewed with finite variance. Why would even this standard error fail for independent standard Cauchy observations?",
    "用 n 乘图中的成功频率还原整数计数。对计数至多为 k 的事件，正态近似应把上界放在相邻两整数之间的哪里？": "Recover the count by multiplying the frequency by n. For at most k successes, where between adjacent integers should the corrected normal upper endpoint lie?",
    "图中成功概率固定为 0.3。若让 n 增大且成功概率逐渐减小，使期望次数保持不变，哪种近似更合适？": "Here the success probability stays at 0.3. What approximation is natural if n grows while the success probability falls so that the expected count stays fixed?",
    "将误差限与理论标准误比较。若保持双侧置信水平，想把半宽减半，样本量约需怎样改变？": "Compare a desired error tolerance with the standard error. At fixed two-sided confidence, what change in sample size would halve the margin?",
    "把 n 次试验中的成功解释为有需求。超过容量 k 对应的均值阈值是多少？连续性修正后再换算一次。": "Count a success as a unit of demand. Which mean threshold corresponds to exceeding capacity k? Translate again after continuity correction.",
    "同一个均值误差限，分别用方差上界和正态分位数规划样本量。哪一种需要近似分布足够准确？": "For one tolerance, compare planning with a variance bound and with normal quantiles. Which method relies on an accurate distributional approximation?",
    "区分已设定的总体均值、每次重新抽取的样本均值和计算误差时用到的标准误。哪个量随样本改变？": "Distinguish the fixed population mean, the newly drawn sample mean and the theoretical standard error. Which changes from sample to sample?",
    "先抽一组，再抽多组。对同一组内的 n 个独立观测，联合密度或联合概率可以怎样写成乘积？": "Draw one sample and then many. How would independence factor the joint density or joint mass of the n observations within one sample?",
    "区分首组均值与总体参数。若总体均值未知，首组经验分布在该未知点的取值还能仅凭样本得到吗？": "Compare the first sample mean and the population parameter. Can you evaluate the empirical CDF at an unknown population mean using only the observations?",
    "用单抽查看一次具体观测的汇总，再连抽 500 组。哪个层次对应随机样本，哪个层次对应抽样分布？": "Inspect one sample summary and then draw 500 groups. Which level refers to a sample and which to a sampling distribution?",
    "比较上方离散点概率与下方均值直方图。下方按组距折算高度，如何从柱面积还原相对频数？": "Compare the point masses above with the histogram of means below. How do bin width and height recover relative frequency?",
    "用直方图的各组中点和柱面积估计均值，再与全部组的均值比较。首组五数只描述其中一组。": "Estimate the mean using bin midpoints and areas, and compare it with the mean across all groups. The five-number summary describes only the first group.",
    "直方图合并了同组的观测。若需保留每个原始值，应在分组前如何用茎和叶记录？": "A histogram pools values within bins. How would you use stems and leaves before grouping to retain the original measurements?",
    "首组五数依次为最小值、下四分位数、中位数、上四分位数、最大值。用从零起算的 (n−1)q 位置线性插值，核对四分位距。": "The first five numbers are the minimum, lower quartile, median, upper quartile and maximum. Use linear interpolation at zero-based position (n−1)q to check the IQR.",
    "用首组两个四分位数向外各延伸 1.5 倍四分位距。围栏外有几项？须线应止于围栏还是最远的围栏内观测？": "Extend the quartiles by 1.5 times the IQR on either side. Count the observations beyond the fences. Do whiskers stop at a fence or at the most extreme observation within it?",
    "固定样本量，分别抽取均匀总体和指数总体。用两组五数画并列箱线图，比较中位数、四分位距和离群点。": "At fixed n, sample the uniform and exponential populations. Make side-by-side boxplots from the two summaries and compare medians, IQRs and possible outliers.",
    "首组 Fn(μ) 数出不超过总体均值的观测。切到伯努利总体，重复取值会使经验分布的一次跳幅怎样改变？": "In the first sample Fn(μ) counts observations at or below the population mean. Use the Bernoulli population to see how ties affect jump sizes.",
    "这里每组都从已设定的总体抽取。若要改做自助法，应把哪一个经验分布作为放回抽样的来源？": "Every group here comes from the specified population. For a bootstrap instead, which empirical distribution would you sample with replacement?",
    "用首组五数观察极差与中位数。增大样本量后，为什么这两个统计量无需跟样本均值服从同一种抽样分布？": "Follow the first sample range and median. As n grows, why might their sampling laws differ from that of the mean?",
    "首组 S² 对一个样本的离差平方和除以 n−1。比较多组均值的标准差，解释分母和统计对象的差异。": "The first S² divides the within-sample sum of squared deviations by n−1. Compare it with the standard deviation across sample means. How do their denominators and targets differ?",
    "把首组相对样本均值的离差改成相对总体均值的偏差。两种平方和相差哪一项？再利用样本均值方差取期望。": "Recenter the first group at the population mean. What term separates the two sums of squares? Take expectations using the variance of the sample mean.",
    "用首组 S² 观察方差估计。即使反复抽样的平均方差估计正确，对每次结果开平方后再平均是否仍无偏？": "Study the first sample variance. Even if repeated variance estimates average to the truth, what happens to bias when you take square roots before averaging?",
    "从一个标准正态变量的平方开始。将自由度依次取为 1、2、3，对照独立平方项增加时曲线形状的变化。": "Start with the square of one standard normal variable. Compare degrees 1, 2 and 3 as independent squares are added.",
    "用自由度 4 观察期望和方差。将其拆成两个独立的卡方变量时，自由度和方差怎样分配？": "Read the mean and variance at four degrees of freedom. If you split the variable into two independent chi-square terms, what happens to the degrees of freedom and variance?",
    "先逐项减去正态均值并除以对应的标准差，再把相互独立的标准化项平方求和。检查哪些不等权平方和不能直接套这条曲线。": "Subtract each normal mean and divide by its standard deviation before summing independent squares. Which unequal weights would prevent using this curve directly?",
    "增大自由度，观察标准差与均值之比。若要与标准正态曲线比较，还须怎样中心化和缩放？": "Increase the degrees of freedom and compare standard deviation with mean. How should you center and scale before comparing to a standard normal?",
    "从卡方曲线切到学生 t 与 F。分别写出比值的分子、分母及独立性前提，记录各自的自由度。": "Switch from chi-square to Student t and F. Identify numerator, denominator, independence and degrees of freedom in each construction.",
    "在标准正态分子下，分母应是独立卡方变量除以自由度再开方。给定比值若缺少归一因子，如何补齐？": "For a standard normal numerator the denominator is the square root of an independent chi-square divided by its degrees of freedom. Restore any missing normalization.",
    "改变两个自由度，检查 F 比值中哪一个属于分子。若只交换分母分子而不归一化，结果是否仍服从标准 F 分布？": "Vary both degrees of freedom. Which belongs to the numerator? What happens to the F law if you omit scaling each chi-square by its degrees of freedom?",
    "先记录左尾分位点，再交换自由度并切到同概率的右尾。两个临界值的乘积应是多少？": "Record a lower-tail quantile. Swap the two degrees of freedom and use the same upper-tail probability. What product should the two critical values give?",
    "固定标准正态分布。比较同一概率参数下的右尾与双侧临界值，注意双侧时每边只占一半。": "Keep the standard normal law. Compare upper and two-sided cutoffs for the same probability setting. Each tail gets half the total in the two-sided case.",
    "先用 t 分布验证两尾的对称性，再换成 F 分布。为什么此时要交换自由度并取倒数？": "Check t symmetry before switching to F. Why does an F tail conversion require swapping the degrees of freedom and taking a reciprocal?",
    "把自由度 10 的学生 t 分布双侧临界值平方，与第一自由度为 1、第二自由度为 10 的 F 分布右尾临界值比较。": "Square a two-sided t cutoff with 10 degrees of freedom. Compare it with the upper-tail F cutoff with degrees 1 and 10 at the same total level.",
    "取 13 个独立正态观测。观察中心化后残差平方和的自由度，再说明为什么均值与方差独立还需要分布条件。": "For 13 independent normal observations, read the residual degrees of freedom after centering. Which distributional property gives independence of mean and variance?",
    "用样本均值和 S² 组装学生枢轴量。若总体方差为 σ²，可由卡方变量的方差核对 Var(S²)=2σ⁴/(n−1)。": "Use the sample mean and S² in a Student pivot. Check Var(S²)=2σ⁴/(n−1) using the variance of the chi-square law.",
    "比较按真均值与样本均值中心化的离差平方和。前者除以总体方差后自由度为 n，后者为何少一维？": "Compare sums of squares about the true and fitted means. Scaling by the population variance gives n degrees of freedom for the first. Why does the second lose one?",
    "图中正态样本给出均值与样本方差。观察一次取值无法证明两个统计量独立。用正态向量的正交分解解释独立性。": "One realization of the mean and sample variance cannot establish independence. Use orthogonal projections of a Gaussian vector to explain it.",
    "只取图中前两组独立正态样本，比较均值差与两个样本方差之比。注意区分方差比和三组均值检验的 F。": "Consider only the first two independent normal samples. Distinguish their variance ratio from the F statistic testing equality of all three means.",
    "取前两组，每组 6 项。用各自的残差自由度合并样本方差，核对两组合并 t 的分母。": "Use the first two groups of six. Pool their variances using residual degrees of freedom and check the denominator of the two-sample t statistic.",
    "用前两组的合并方差计算 t 的平方。比较只取两组的 F 与图中三组的 F，二者分子的自由度各是多少？": "Use the first two groups to compute the pooled t squared. Compare the two-group and three-group F statistics. What are their numerator degrees of freedom?",
    "移动真实参数和试探参数，区分固定的模型真值、依赖全样本的估计规则和这次样本得到的数值。": "Vary the true and trial values. Distinguish a fixed model parameter, an estimator as a function of the sample and its value on this run.",
    "若正态均值已知，一阶矩不再包含方差信息。比较样本一阶与二阶矩，哪个能识别未知方差？": "With known normal mean the first moment carries no variance information. Which sample moment can identify the variance?",
    "从正态样本的一、二阶矩建立两个方程。切到均匀模型后，若两个端点都未知，还需检查哪种取值约束？": "Build two equations from the normal first and second moments. For a uniform law with both endpoints unknown, what support restrictions must you check?",
    "估计方差时比较两种分母。把离差平方和除以 n 是正态均值未知时的极大似然估计。改成 n−1 后，期望如何变化？": "Compare variance denominators. In a normal sample with unknown mean, dividing the centered sum of squares by n gives the MLE. What changes in expectation with n−1?",
    "图为起点固定在零的指数模型。若还允许未知平移量，均值和方差两个方程应怎样反解位置与率？": "The exponential model here starts at zero. With an unknown shift, how could the first two moments identify location and rate?",
    "先看正态均值的内点极大，再切到均匀上界。为什么后一种模型的最大值可能出现在可行域边界？": "Compare the interior normal-mean maximum with the uniform upper endpoint. Why can the second maximum occur on the boundary?",
    "把试探上界移到样本最大值两边。若模型规定支集必须严格小于上界，原来的端点还能取到吗？": "Move the trial bound across the sample maximum. If the model requires every observation strictly below the bound, is the boundary optimum attained?",
    "曲线按已知标准差 0.85 画出。另把方差也作为未知参数，由完整似然先求均值，再检验方差估计使用哪个分母。": "The curve fixes the standard deviation at 0.85. For a separate two-parameter fit, maximize over the mean first. Which denominator gives the variance MLE?",
    "观察同一组样本的两种方差估计。总体均值已知时应围绕哪个值求平方和？比较相应的期望。": "Study the two variance estimates for the same sample. When the mean is known, which center belongs in the sum of squares? Compare expectations.",
    "从无平移指数似然开始。若增加位置参数，支集约束会如何改变？对数正态模型则先检查所有观测是否为正。": "Start with an unshifted exponential. How would a location parameter change the support constraint? For a lognormal model first check positivity.",
    "先找让所有样本都落在闭支集内的上界范围。从范围左端开始，增大上界时均匀似然如何变化？": "Find the upper endpoints whose closed support contains all observations. From the smallest feasible endpoint onward, how does the uniform likelihood change?",
    "先固定左端为 0，再允许两个闭端点都未知。哪一个最短区间能包含全部样本？": "First keep the left endpoint at zero. If both endpoints are free and included, which shortest interval contains every observation?",
    "图中起点为零。若改成未知起点且包含左端，样本最小值如何约束它？选好起点后再估计指数率。": "The graph fixes the lower endpoint at zero. With an unknown included endpoint, how does the sample minimum constrain it? Estimate rate after fitting the endpoint.",
    "比较完整样本与时刻 1 右删失的失效率估计。未失效的样本只贡献观察时长。若无失效，正率范围内有无极大值？": "Compare the full sample with censoring at time 1. A censored observation contributes only exposure. If there are no failures, is a positive maximizing rate attained?",
    "估计均值的平方时，把极大似然估计代入平方函数。即使变换非单射，如何用参数原像上的似然上确界说明结论？": "Square the mean MLE to estimate its square. For a many-to-one transformation, how would you justify this using the likelihood supremum over each preimage?",
    "正态均值的样本均值估计无偏。将它平方，比较平方的期望与均值的平方。差值与样本量有何关系？": "A sample mean is unbiased for the normal mean. After squaring, what separates its expectation from the squared mean? How does the difference depend on n?",
    "比较均匀分布的矩估计与样本最大值。方程有解是否就能保证估出的支集包含全部样本？": "Compare the uniform moment estimate with the maximum. Does solving the moment equation guarantee that the estimated support contains all observations?",
    "从图中的样本均值出发。若改用带权和，要对所有均值都无偏，所有权重之和应满足什么条件？": "Start from the sample mean. If it is replaced by a weighted sum, what constraint on the weights ensures unbiasedness for every mean?",
    "用图中的 S² 表示一组的无偏方差估计。再取独立第二组。要最小化无偏加权估计的方差，应比较哪两个估计方差？": "Use S² as one unbiased variance estimate and take a second independent sample. Which two variances determine minimum-variance unbiased weights?",
    "用离差平方和核对 S²，再把相邻差平方展开。相邻两项可能共享观测，求期望时是否需要它们独立？": "Verify S² and expand successive squared differences. Neighboring differences share observations. Is independence needed when summing expectations?",
    "对独立同方差观测，先限定线性估计无偏，再比较权重平方和。图中的等权均值为何能达到下界？": "For independent observations of equal variance, impose unbiasedness and compare sums of squared weights. Why does the equal-weight mean attain the bound?",
    "先跟踪正态样本均值和方差估计。再换成均匀模型，观察极值随样本量变化。有限路径是否足以证明相合性？": "Track the normal sample mean and variance estimates. Switch to a uniform model and follow the extreme as n changes. Can any finite path establish consistency?",
    "重新抽取 50 个区间，比较每批覆盖比例。固定了一条具体区间以后，置信水平描述的是哪一种重复抽样性质？": "Resample the 50 intervals and compare coverage fractions. Once a particular interval is observed, which repeated-sampling property does the confidence level describe?",
    "总体标准差已知为 1。将样本均值的误差除以标准误，所得变量的分布为什么不依赖未知均值？": "The known population standard deviation is 1. Why does the standardized error of the sample mean have a law independent of the unknown mean?",
    "按标准正态双尾概率取两个临界值。若枢轴量是样本均值减真均值再除以已知标准误，怎样由两端反解真均值区间？": "Select two standard normal cutoffs. If the pivot is the sample mean minus its true mean divided by a known standard error, how do you isolate the unknown mean?",
    "图中为未平移指数样本。用完整样本，样本和乘以两倍真实率服从自由度 2n 的卡方分布。怎样反解率的区间？": "For complete unshifted exponential data, twice the true rate times the sample sum is chi-square with 2n degrees of freedom. How do you invert it for a rate interval?",
    "用置信水平按钮改变双侧区间。每侧尾概率与区间总宽如何变化？下方 α 滑块单独控制检验。": "Change the two-sided confidence level. What happens to each tail and the full width? The α slider separately controls the test.",
    "改变样本量和置信水平。遮住均值与半宽读数，怎样用一个区间的两端还原中心与半宽？再结合已知标准差反推样本量。": "Change n and confidence. Recover the center and half-width of one interval from its endpoints. With the known standard deviation, recover n.",
    "图中 50 条区间使用已知标准差。对照上方另例，若总体方差未知且样本标准差为 1，应使用哪个自由度的 t 分位数？": "The 50 intervals use a known standard deviation. In the separate example with unknown variance and sample SD 1, what degrees of freedom specify the t cutoff?",
    "把另例的 S=1 换成实际样本标准差。用显示的 t 半宽按比例放缩，注意先由离差平方和除以 n−1 求 S²。": "Replace the illustrative S=1 by the observed sample SD. Scale the t half-width accordingly, using n−1 in the sample variance.",
    "比较已知标准差为 1 的正态区间与另例中 S=1 的 t 区间。实际样本标准差变化后，还能只凭临界值比较宽度吗？": "Compare the normal interval for known SD 1 with the t interval for S=1. Is comparing critical values sufficient when the observed sample SD changes?",
    "先由样本和与平方和还原离差平方和。以上方另例的 t 半宽为单位，求实际样本的区间总宽。": "Reconstruct the centered sum of squares from the sum and sum of squares. Use the t margin for S=1 to find the full width in your sample.",
    "注意上方另例中 S² 围绕样本均值计算。中心若改成已知真均值，卡方自由度会怎样变化？": "The separate example uses S² about the sample mean. How would using a known population mean change the chi-square degrees of freedom?",
    "只看上方正态样本 S=1 的方差区间，图中 50 条仍为均值区间。用两端乘回对应的卡方分位点，为什么分位点顺序与区间端点相反？": "Read the variance interval for the separate S=1 example. The 50 lines are mean intervals. Multiply each variance limit by its chi-square quantile. Why is their order reversed?",
    "取上方另例中的正态方差区间，分别对两个正端点开平方。怎样验证标准差区间的置信水平不变？": "Take square roots of the positive endpoints in the separate normal variance example. Why is coverage unchanged for the standard deviation?",
    "用右尾检验中的单侧置信下限，与等置信水平的双侧区间左端比较。两种构造分给左尾的概率相同吗？": "Compare the lower confidence bound associated with a right-tailed test with the lower endpoint of a two-sided interval at equal confidence. How are tail probabilities allocated?",
    "选伯努利总体。图中理论标准误按真比例计算。构造 Wald 区间时要改用首组频率，检查靠近 0 或 1 时的近似风险。": "For Bernoulli data the plotted theoretical standard error uses the true proportion. Use the first sample frequency instead for a Wald interval. What goes wrong near 0 or 1?",
    "偏态总体下比较不同样本量的均值分布。用首组样本标准差代替未知总体标准差，说明为什么大样本区间只具有近似保证。": "Compare distributions of sample means at different sizes under skewness. Replace the population SD by the first sample SD. Why is large-sample coverage approximate?",
    "图示一个正态均值的已知方差区间。对两个独立均值之差，应把哪两个估计误差的方差相加，再开平方求标准误？": "The graph covers one normal mean at known variance. Which two error variances do you add before taking the square root for the difference of independent means?",
    "先核对单样本 t 半宽。若两独立正态样本有相同未知方差，合并离差平方和以后应使用几个自由度？": "Check the one-sample t half-width. For two independent normal samples with a common unknown variance, which degrees of freedom accompany the pooled sum of squares?",
    "双侧区间对应同水平的双侧检验。将图中的均值替换为均值差、采用差的标准误，再检查区间是否包含零。右尾图是另一种检验。": "Invert the matching two-sided test. Replace the mean by a mean difference and use its standard error. Check whether the interval contains zero. The right-tailed graph represents a different test.",
    "以单样本 t 区间为对照。两组方差不宜合并时，应怎样用两个样本方差与样本量近似标准误和 Welch 自由度？": "Compare with a one-sample t interval. Without pooling, how do the two sample variances and sizes determine the standard error and approximate Welch degrees of freedom?",
    "图中两个坐标作为一对观测。能否配对取决于采集方式。比较同一对象的前后两次测量和两组独立抽样。": "Think of the coordinates as a pair. Pairing depends on study design. Compare before-and-after measurements on one person with two independent samples.",
    "用图中差值方差构想每对的差。若各对独立且差值同服从正态分布，对 n 个差值作区间估计需要几个自由度？": "Use the variance of differences to describe pairs. With n independent identically distributed normal differences, how many degrees of freedom does a paired t interval use?",
    "固定两项标准差，调节相关系数正负，观察差值方差。把配对样本错当独立会把标准误推向哪一边？": "Fix both standard deviations and change the sign of correlation. In which direction would ignoring pairing bias the calculated standard error?",
    "两独立正态样本的样本方差比除以真方差比是 F 枢轴量。核对分子和分母自由度，再用双尾分位点反解。": "For independent normal samples, divide the sample variance ratio by the population variance ratio. Match the F degrees of freedom and invert the two tail cutoffs.",
    "交换两组后对调自由度，用同概率的另一尾分位数取倒数。方差比区间的上下限次序如何改变？": "Swap the samples and degrees of freedom. Reciprocate the corresponding opposite-tail quantile. How do the variance ratio endpoints change order?",
    "比较双侧方差比检验的非拒绝区与反解的区间。检验两方差相等时，应检查区间是否包含哪个值？": "Compare the acceptance region for a two-sided variance ratio test with its inverted interval. Which ratio corresponds to equality?",
    "固定置信水平，记录样本量及区间半宽。将 n 增大到四倍时，半宽和总宽各怎样变化？": "Keep the confidence level fixed and record n and the half-width. What happens to half-width and full width when n quadruples?",
    "从均值区间的半宽反解样本量，向上取整。若改为比例规划且事先没有信息，用哪个比例可使二项方差最大？": "Solve the mean margin formula for n and round up. For proportion planning without prior information, which probability maximizes Bernoulli variance?",
    "将预算换算成最大样本量。保持 n 不变，比较三种置信水平下的半宽。给定目标半宽后，预算是否足够？": "Convert the budget to a maximum sample size and hold n fixed. Compare margins at all three confidence levels. Is the budget sufficient for the desired precision?",
    "图中采用右尾备择。保持零假设不变，把研究问题依次改成减少、改变，拒绝域应分别放在哪里？": "The plot uses a right-tailed alternative. Keep the null fixed but test for a decrease and then for any change. Where should the rejection regions lie?",
    "先根据研究目标选定方向，再看首组样本均值。为什么不能看过数据后再挑更有利的单尾？": "Choose the direction from the research question before looking at the sample mean. Why is selecting the favorable tail after seeing the data invalid?",
    "用首组均值走完一次右尾检验，依次报告假设、水平、统计量、p 值和结论。用单侧置信下限复核。": "Use the first mean for a right-tailed test. Report hypotheses, level, statistic, p-value and conclusion. Cross-check against the one-sided lower bound.",
    "比较单侧与双侧临界值。固定备择偏移，观察右尾检验在两个分布重叠时的 β。": "Compare one-sided and two-sided cutoffs. At a fixed alternative shift, read the right-tailed type II error where the distributions overlap.",
    "只看零假设下的曲线。首组右尾 p 值是从实际统计量往右的面积，临界值右边的面积则是什么？": "Look only at the null curve. The upper p-value is the area to the right of the observed statistic. What is the area to the right of the critical value?",
    "同一首组均值给出右尾与双侧 p 值。若首组均值为负，为什么不能直接把右尾 p 值乘以二？": "The same first mean gives upper-tail and two-sided p-values. Why does doubling the upper p-value fail for a negative mean?",
    "尝试让偏移很小。若首组结果未拒绝零假设，结合功效解释为什么仍不能判定均值相等。": "Try a small effect. When the first result fails to reject the null, use the power to explain why this does not establish equality.",
    "保持偏移不变，逐步增加样本量。拒绝概率变大时，实际效应本身有没有增大？": "Hold the effect fixed and increase sample size. Does higher rejection probability imply a larger effect?",
    "保持正偏移和样本量不变，收紧显著性水平。分别从两条曲线读出第一类和第二类错误率的变化。": "Keep the positive shift and n fixed. Reduce the significance level and compare both error probabilities under the two curves.",
    "把漏检损失与误报损失分别对应到 β 和 α。若代价不同，如何比较不同临界值下的预期损失？": "Relate missed detections and false alarms to β and α. If their costs differ, how would you compare expected loss under different cutoffs?",
    "固定正偏移和 α，增大 n 直到 β 达到目标上限。再检查前一个样本量，确认是否取到了最小整数。": "Fix a positive shift and α. Increase n until β meets its target. Check the previous sample size to see whether the integer is minimal.",
    "用首组双侧 p 值与同水平的双侧区间核对零是否被排除。右尾曲线须改配单侧下限。": "Compare the first two-sided p-value with the corresponding two-sided interval to see whether zero is excluded. Match the right-tail curve to a one-sided lower bound.",
    "用首组的单侧下限和双侧区间分别比较同一个基准值。若改变零假设均值，必须怎样平移比较基准？": "Compare a benchmark with both the first lower bound and the first two-sided interval. How would you shift the comparison for a different null mean?",
    "先核对效应方向、标准误和置信水平。若检验与区间的结论不同，检查两者使用的尾数及水平是否匹配。": "Check direction, standard error and confidence level. If test and interval disagree, do they use matching tails and levels?",
    "图中曲线使用已知标准差 1。若要由样本估计标准差，应怎样改造统计量？再参照另例的 t 临界值与自由度。": "The plotted normal test uses known SD 1. How must the statistic change when estimating the SD? Consult the separate t example and its degrees of freedom.",
    "把首组均值对应的右尾 p 值与显著性水平比较。逐步调节 α，检查临界值越过该均值时的决策。": "Compare the first sample's upper p-value with the level. Move α and check when the cutoff crosses that mean.",
    "先看上方另例 S=1 的方差区间。对同水平的等尾双侧方差检验，检查给定方差是否在区间内。下图右尾曲线只检验均值。": "Use the separate S=1 variance interval for an equal-tail variance test at matching level. Is the specified variance inside? The plotted right-tail test concerns a mean.",
    "图中演示已知标准误的正态检验。做单比例得分检验时，应代入原假设比例来算标准误，再检查正态近似条件。": "The graph shows a normal test with known standard error. In a one-proportion score test, use the null proportion in the standard error and check the normal approximation.",
    "工艺波动对应方差。比较上方正态样本方差区间与给定基准。若只关心波动增大，卡方检验应取哪一尾？": "Process variation concerns variance. Compare the illustrative normal variance interval with the benchmark. Which chi-square tail corresponds to increased variation?",
    "将横轴上的均值看成减去原假设基准后的均值差。两组独立且方差已知时，怎样把两个均值方差相加并换到标准化刻度？": "Read the horizontal coordinate as a centered mean difference. For independent samples of known variances, how should the sampling variances combine before standardization?",
    "只取前两组，检查等方差假设。比较合并方差、自由度为 10 的 t 与双侧检验对应的两组 F。": "Use only the first two groups under a common variance. Compare the pooled variance, t with 10 degrees of freedom and its matching two-group F.",
    "右尾曲线以已知标准误演示功效。用于两比例实验规划时，先指定基准比例、最小效应和两组分配，再重算标准误。": "Use the known-error chart to study power. For planning a two-proportion experiment, specify the baseline, minimum effect and allocation, then recompute standard errors.",
    "图中每个点代表一对标准化观测。对相互独立的正态差值样本，怎样用差值的样本标准差构造配对 t 统计量？": "Each point represents paired standardized observations. For independent normal differences, use the sample SD of differences to form a paired t statistic.",
    "先按每对做差，再与把两组当成独立样本比较。即使图中协方差为零，两种设计的残差自由度是否相同？": "Compare a difference per pair with two independent samples. Even with zero displayed covariance, would the two designs use the same residual degrees of freedom?",
    "让相关系数经过零点，记录差值方差。漏掉协方差项时，估计的标准误会怎样偏离？": "Move the correlation through zero and read the variance of differences. How would omitting covariance affect the calculated standard error?",
    "以两组独立正态样本为前提。先确定哪一组方差放在分子，再根据备择假设选择左尾、右尾或双尾。": "For independent normal samples, choose the numerator variance first, then select the lower, upper or both tails to match the alternative.",
    "方差比检验使用 F。若接着用合并方差作均值检验，为何不能仅凭方差检验未拒绝就断定方差相等？": "The variance ratio uses F. Why does failing to reject equal variances fall short of establishing that assumption for a pooled mean test?",
    "交换两组，统计量取倒数，自由度互换。核对双侧检验的左尾与右尾是否一起交换。": "Swap the samples. Reciprocate the statistic and interchange degrees of freedom. Do the tails of the two-sided test swap too?",
    "合并稀疏组后重新确定组数与自由度。皮尔逊统计量大表示偏离更强，拒绝域应在右尾。": "Recount categories and degrees of freedom after combining sparse cells. Larger Pearson statistics indicate greater discrepancy, so use the upper tail.",
    "先按给定的类别概率算期望频数。若有五组且没有估参，为什么卡方自由度为四？": "Use the specified cell probabilities for expected counts. Why do five categories with no fitted parameters give four degrees of freedom?",
    "从五组完全指定的模型开始。若在通常正则条件下由分组频数估计一个独立参数，自由度如何变化？": "Start with five categories. If one identifiable parameter is fitted from the grouped counts under the usual regularity conditions, what happens to degrees of freedom?",
    "用行列边缘算 2 行 3 列独立模型的期望频数。核对卡方近似的自由度，再看右尾。": "Use margins to compute expected counts in a two-by-three table under independence. Check the chi-square degrees of freedom and upper tail.",
    "以 3 行 4 列的独立性检验为例。扣除行列限制后还剩几个自由度？统计量越大，右尾面积如何变化？": "For a three-by-four independence test, how many degrees of freedom remain after the marginal constraints? How does the upper tail change as the statistic rises?",
    "四格表的大样本卡方近似取一个自由度。比较修正前后的统计量，说明稀疏样本为何还需考虑精确检验。": "The large-sample chi-square approximation for a two-by-two table has one degree of freedom. Compare corrected and uncorrected statistics. Why consider exact methods for sparse tables?",
    "比较一次总体 F 检验与三次两两比较的原假设。若整体检验拒绝，能否直接指出具体哪两组不同？": "Compare the null hypotheses of a single global F test and three pairwise tests. Does global rejection identify a particular pair?",
    "选择等均值预设观察 F，切换到其他预设后再增大组间差距。未拒绝总体零假设时能否证明所有均值相等？": "Select the equal-means example and inspect F, then change the preset to increase the group gap. Can failing to reject establish equality?",
    "图中三组人数相同。若只给第一组增加观测，总均值与组间平方和中的权重都要怎样改？": "The three groups here have equal sizes. Add observations to just the first group on paper. How must the weights change in both the grand mean and the between-group sum of squares?",
    "仅保留前两组。比较 t 的平方与两组 F，再对照图中保留三组时的分子、分母自由度。": "Keep just the first two groups and compare the squared t with their F. Contrast the numerator and denominator degrees of freedom for the full three-group graph.",
    "图演示单因素分解。另将三组看成三行、同一列视为同一区组。每格仅一项且采用可加模型时，列效应会从哪部分平方和中分出？": "The plot uses one factor. Now treat the three groups as rows and columns as blocks. With one observation per cell under additivity, where would the column sum of squares come from?",
    "图中只比较一个因素。若每组再按另一因素分层，哪些均值差的变化构成交互作用？检验交互作用需要怎样的组内重复？": "The graph compares one factor. Add a second factor within groups. How do changes in mean differences reveal interaction? What replication supports its test?",
    "把图中的三组看作三种配方。若每批原料都试用三种配方，如何在批次内随机分配？区组项会占去几个自由度？": "Read the three groups as three recipes. If every batch receives every recipe, how should assignment be randomized within a batch? How many degrees of freedom do blocks use?",
    "纵线表示观测对指定直线的偏离。将试探线调到拟合线，比较可计算的残差与相对真实回归线的随机误差。": "Vertical segments measure deviations from the chosen line. Align it with the fitted line. Distinguish computed residuals from random errors about the true regression line.",
    "先从图中读取决定系数，再在纸上交换横纵变量计算反向回归斜率。两条斜率之积为何等于相关系数平方？": "Read R squared, then reverse x and y on paper and compute the reverse regression slope. Why does the product equal the squared correlation?",
    "当前散点用于识别弯曲，可能含非正坐标。另取满足正值条件的数据，比较指数模型与幂模型分别应对哪一轴取对数。": "Use these points to see curvature. They may include nonpositive coordinates. For separate positive data, which axes should be logged for exponential and power models?",
    "用图中的 14 个观测拟合含截距直线。求残差平方和后为何要除以 12？若再添一个独立解释变量，自由度怎样变化？": "Fit the 14 observations with slope and intercept. Why divide residual sum of squares by 12? What changes if you add a linearly independent predictor?",
    "观察过重心的拟合线。将残差求和，再分别乘横坐标后求和。为什么两式都为零仍不足以判定真实关系线性？": "The fit passes through the centroid. Sum the residuals, then their products with x. Why do two zeros fail to establish that the true relationship is linear?",
    "比较零斜率 t 的平方和回归 F。注意区分回归的一个分子自由度与上方三组方差分析的两个分子自由度。": "Compare the squared slope t and the regression F. Regression uses one numerator degree of freedom, unlike the two in the separate three-group ANOVA.",
    "观察每个点在拟合直线上方还是下方。按横坐标排列有符号残差，查看是否呈系统弯曲。若查时间依赖，应改按什么顺序？": "Record the sign of each residual and look for curvature in x order. What ordering would be needed to investigate dependence over time?",
    "改变末点，观察斜率与预测带宽。若两个变量受同一时间趋势驱动，较高的决定系数能否说明因果方向？": "Move the last observation and inspect slope and prediction width. Can high R squared establish causation when both variables share a time trend?",
    "先看斜率区间，再在平方和视图观察各点的条件均值区间。切到预测视图后，针对单个新观测应多计入哪项不确定性？": "Read the slope interval, then use the sums-of-squares view for pointwise mean intervals. Which extra uncertainty enters the prediction view for one new observation?",
    "对比散点中心与远离中心处的预测带宽。若图中已有明显弯曲，为什么不能只凭直线模型的窄区间断定预测可靠？": "Compare pointwise prediction widths near the data center and far away. With visible curvature, why would a narrow linear-model interval give insufficient assurance?",
}


def _bilingual_script(
    script: str,
    *,
    lesson: dict[str, Any],
    labels: list[str],
    texts: dict[str, str | list[str]],
    aria: dict[str, str],
) -> str:
    """Supply mathematical English where the shell translates after building.

    The shell sets the document language before the first script runs. Leave
    all controls in place so their values and listeners survive a mode change.
    Only constant, author-written strings are supplied here.
    """
    caption = lesson.get("subtitle_zh")
    if isinstance(caption, str) and caption in _LESSON_SUBTITLES:
        texts[".kit-sub"] = _LESSON_SUBTITLES[caption]
    copy = json.dumps([labels, texts, aria], ensure_ascii=False).replace("<", "\\u003c")
    return (
        """(function(){
var inEnglish = document.documentElement && document.documentElement.lang === 'en';
if (inEnglish) {
  var copy = """
        + copy
        + """;
  document.querySelectorAll('.ctrl-bar label').forEach(function(label, i) {
    var text = copy[0][i];
    if (!text) return;
    Array.from(label.childNodes).forEach(function(child) {
      if (child.nodeType === 3 || (child.nodeType === 1 && child.matches('i,sub'))) child.remove();
    });
    if (label.querySelector('input[type=checkbox]')) label.append(' ' + text);
    else label.prepend(text + ' ');
  });
  Object.keys(copy[1]).forEach(function(selector) {
    var lines = copy[1][selector];
    document.querySelectorAll(selector).forEach(function(node, i) {
      var line = Array.isArray(lines) ? lines[i] : lines;
      if (!line) return;
      var figureNumber = node.querySelector('.fig-n');
      node.textContent = line;
      if (figureNumber) node.prepend(figureNumber);
    });
  });
  Object.keys(copy[2]).forEach(function(selector) {
    var node = document.querySelector(selector);
    if (node) node.setAttribute('aria-label', copy[2][selector]);
  });
}
"""
        + script
        + "\n})();"
    )


def _stats_lab(script: str) -> str:
    """Keep statistical calculations separate from chart scaling."""
    return _lab(
        _DISTRIBUTION_JS
        + r"""
// Inactive modes are drawn lazily. Restore their original, translated
// layers as well, so a reset cannot retain a previous sample or path.
function bindViews(reset,draw,ids){
  const layers=ids.map(id=>el(id).cloneNode(true));
  bind(reset,draw,null,()=>{
    for (const layer of layers) el(layer.id).replaceWith(layer.cloneNode(true));
  });
}
function add(id,type,attrs){
  const g=el(id),node=document.createElementNS(g.namespaceURI,type);
  for (const key in attrs) node.setAttribute(key,String(attrs[key]));
  g.appendChild(node);
  return node;
}
function clear(id){
  const g=el(id);
  while (g.firstChild) g.removeChild(g.firstChild);
}
function show(id,on){ el(id).style.display=on?'inline':'none'; }
function bar(id,y,h){ set(id,{y:y-h,height:h}); }
function segment(id,x1,y1,x2,y2){ set(id,{x1,y1,x2,y2}); }
const sum=a=>a.reduce((x,y)=>x+y,0);
const mean=a=>sum(a)/a.length;
const seq=(n,f)=>Array.from({length:n},(_,i)=>f(i));
function plot(n,a,b,x,y){
  return seq(n+1,i=>{
    const u=a+(b-a)*i/n;
    return (i?'L':'M')+fmt(x(u),4)+' '+fmt(y(u),4);
  }).join('');
}
"""
        + script
    )
