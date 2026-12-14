export type WrappedTitle = {
  lines: string[];
  maxVisualUnits: number;
};

const NO_LINE_START = /^[，。！？；：、）】》〉”’]/;
const NO_LINE_END = /[（【《〈“‘]$/;
const WEAK_START = /^(?:的|了|着|过|和|与|及|或|而|但|却|就|都|也|很|更|最)(?![\u4e00-\u9fff])/;
// v10.29: 去掉裸"对"（在"选对/看对"里是动补后半，误判频率极高），改用双字"对于"
const CLAUSE_START = /^(?:被|把|从|向|对于|由|将|如何|怎么|为何|为什么|能否|是否|避坑|速看|必看|注意|警惕|别错过)/;
const STRONG_END = /[！？。；：]$/;
const SOFT_END = /[，、·・/／]$/;
// v10.29: 动补结构禁断——前行末字是这些动作动词、后行首字是这些结果补语时，切开会撕碎语义
const RESULTATIVE_VERB_TAIL = /[选看说答做走记听写用买卖装抓刷擦洗切办搞画写读吃喝拿放踩踢猜赌算数编]$/;
const RESULTATIVE_COMPLEMENT_HEAD = /^[对错好完懂清准齐净稳透会中掉光死透饱满足够住牢紧松开破碎烂]/;

// v10.29.6: 不可拆双字词表 —— 短视频封面高频出现，拆开就丢词
// 命中规则：line 末字 + rest 首字 组成的 bigram 在此表中，则罚 600
const INSEPARABLE_BIGRAMS = new Set<string>([
  // 时代/程度/时间/频次
  '经典','传统','现代','当代','古代','时代',
  '非常','极其','特别','格外','十分','相当','绝对','彻底','完全','真正','特殊','普通','一般','超级','超强','超高','超快','超值',
  '立即','马上','当天','当年','如今','去年','今年','明年','以后','以前','之前','之后','当前','目前','日前','终于','立刻','瞬间','长期','短期',
  '常常','经常','时常','总是','始终','一直','从来','突然','偶尔','有时','频繁','稀少','罕见',
  // 关联/结构
  '如果','假如','要是','只要','只有','除非','无论','不管','既然','既是','因为','所以','因此','由于','可是','不过','然而','否则','要不','或者','还有','并且','而且','同时','另外','否则','虽然','但是','即使','即便','就算','况且','何况','再者',
  // 指代
  '这个','那个','这些','那些','这样','那样','什么','怎么','为何','多少','几个','几种','几天','几年','哪个','哪些','哪里','哪儿',
  // 量词/时间
  '一些','一点','一下','一次','一遍','一路','一起','一半','半天','半年','半月','全部','所有',
  // 农业作物/农资
  '番茄','黄瓜','玉米','水稻','小麦','蔬菜','水果','种子','化肥','农药','土壤','大棚','温室','种植','栽培','灌溉','施肥','除草','防虫','病害','虫害','丰收','产量','品种','育苗','幼苗','秧苗','成熟','开花','结果','坐果','膨大','亩产','亩收','株距','行距',
  '叶面','根系','根部','茎秆','果实','花蕾','果柄','花期','果期','幼果','老叶','嫩叶','老根','新根','根须','叶片','枝叶','枝条',
  '肥料','磷肥','钾肥','氮肥','复合','有机','无机','微量','元素','氨基','蛋白','糖分','酸性','碱性','中性',
  '雨水','雪水','井水','河水','自来','水源','水质','水肥','水量','水温',
  '春季','夏季','秋季','冬季','立春','立夏','立秋','立冬','早春','晚秋',
  // 动词
  '使用','应用','利用','采用','使得','进行','造成','导致','引起','产生','增加','减少','降低','提高','改善','改良','改变','改造','开始','结束','完成','达到','发生','出现','消失','防止','避免','发现','找到','解决','处理','面对','应对','拒绝','拦截','放弃','坚持','推广','推行','推动','实施','执行','贯彻','落实',
  '教你','教您','告诉','告知','别再','千万','务必','必须','需要','应该','请勿','切勿','绝不','莫要','切记','谨记','牢记',
  '搞定','拿下','赚到','省下','避开','躲过','熬过','挺过','扛过',
  '拆解','分析','解读','讲解','讲清','说清','看懂','搞懂','弄懂','弄清','看透','摸清','算清','捋清','梳理','整理','汇总','总结','归纳','对比','比较','衡量','权衡','评估','评价','测算','估算','核算','核对','核实','核查','验证','验收',
  '吸收','供给','吸取','吸附','缺失','缺乏','不足','过量','过多','过少','充足','丰富','贫瘠',
  // 修饰
  '安全','危险','有效','无效','正确','错误','方便','简单','复杂','容易','困难','健康','疾病','快速','慢速','便宜','昂贵','便捷','高效','低效','稳定','动荡','清晰','模糊','明显','显著','严重','轻微','致命','关键','核心','重要','次要','主要','根本',
  '免费','付费','低价','高价','特价','优惠','实惠','实用','实操','实战',
  // 名词
  '秘诀','方法','方案','办法','诀窍','要点','关键','核心','重点','技术','经验','教程','指南','手册','说明','原理','原因','结果','效果','作用','功能','功效','疗效','药效','肥效',
  '农户','农民','农场','农村','农田','农资','农药','农业','农产','农艺','农技',
  '收入','收益','利润','成本','投入','投资','支出','开销','账单','账目','账本',
  '合同','协议','章程','规定','法规','法律','法条','法则','条款','条件','要求','标准','规范',
  '土地','田地','宅基','耕地','林地','草地','荒地','山地','平地','坡地','滩涂','水田','旱地',
  '流转','出租','出让','转让','转租','招租','招商','承包','承租','租赁','买卖','置换','置办',
  // 政策
  '补贴','奖补','奖励','政策','扶持','支持','鼓励','限制','禁止','规定','出台','发布','实施','截止','申报','申请','审批','备案','登记','公示',
  // 结果/趋势
  '成功','失败','胜利','告捷','告败','翻车','翻身','翻倍','翻番','暴涨','暴跌','大涨','大跌','稳涨','稳定',
  // 双字连词/介词
  '关于','对于','至于','由于','鉴于','基于','为了','为着','根据','按照','依据','结合','综合','考虑','注意','小心',
]);

const hasInseparableAt = (tail: string, head: string): boolean => {
  if (!tail || !head) return false;
  const t = tail.charAt(tail.length - 1);
  const h = head.charAt(0);
  return INSEPARABLE_BIGRAMS.has(t + h);
};

export const visualUnits = (text: string): number => {
  let units = 0;
  for (const char of Array.from(text)) {
    if (/\d/.test(char)) units += 1.15;
    else if (/[A-Za-z]/.test(char)) units += 0.62;
    else if (/\s/.test(char)) units += 0.35;
    else units += 1;
  }
  return units;
};

const clean = (text: string) => text.trim().replace(/^[，、·・/／\s]+|[，、·・/／\s]+$/g, '');

const linePenalty = (line: string, rest: string, target: number, isLast: boolean): number => {
  const units = visualUnits(line);
  let score = Math.pow(units - target, 2);
  if (units > 10.2) score += Math.pow(units - 10.2, 2) * 18;
  if (line.length === 1) score += 500;
  else if (line.length === 2) score += 45;
  if (NO_LINE_START.test(line) || NO_LINE_END.test(line)) score += 220;
  if (WEAK_START.test(line)) score += 150;
  if (!isLast && rest) {
    // v10.29: 动补结构禁断 —— "选/对"、"看/懂"、"记/牢" 这种动作+结果绝不能拆
    if (RESULTATIVE_VERB_TAIL.test(line) && RESULTATIVE_COMPLEMENT_HEAD.test(rest)) score += 600;
    // v10.29.6: 不可拆双字词禁断 —— "经/典"、"叶/面"、"施/肥" 这种双字词绝不能拆
    if (hasInseparableAt(line, rest)) score += 600;
    if (NO_LINE_START.test(rest) || WEAK_START.test(rest)) score += 180;
    if (CLAUSE_START.test(rest)) score -= 32;
    if (STRONG_END.test(line)) score -= 45;
    else if (SOFT_END.test(line)) score -= 20;
  }
  return score;
};

const bestSplit = (text: string, lineCount: number): string[] => {
  const chars = Array.from(text);
  const target = visualUnits(text) / lineCount;
  let bestScore = Number.POSITIVE_INFINITY;
  let bestLines: string[] = [text];

  const visit = (start: number, lines: string[], score: number) => {
    const remaining = lineCount - lines.length;
    if (remaining === 1) {
      const last = clean(chars.slice(start).join(''));
      if (!last) return;
      const finalScore = score + linePenalty(last, '', target, true);
      if (finalScore < bestScore) {
        bestScore = finalScore;
        bestLines = [...lines, last];
      }
      return;
    }
    const maxEnd = chars.length - (remaining - 1) * 2;
    for (let end = start + 2; end <= maxEnd; end++) {
      const line = clean(chars.slice(start, end).join(''));
      const rest = clean(chars.slice(end).join(''));
      if (!line || !rest) continue;
      visit(end, [...lines, line], score + linePenalty(line, rest, target, false));
    }
  };

  visit(0, [], 0);
  return bestLines;
};

export const smartWrapTitle = (raw: string): WrappedTitle => {
  const manual = String(raw || '')
    .split(/[\r\n]+/)
    .map(clean)
    .filter(Boolean);
  const text = clean(manual.join(''));
  if (!text) return {lines: [], maxVisualUnits: 0};

  let lines: string[];
  if (manual.length > 1 && manual.length <= 3) {
    lines = manual;
  } else {
    const total = visualUnits(text);
    const lineCount = total <= 10.2 ? 1 : total <= 18 ? 2 : 3;
    lines = bestSplit(text, lineCount);
  }
  return {lines, maxVisualUnits: Math.max(...lines.map(visualUnits))};
};
