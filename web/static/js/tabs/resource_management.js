/* Resource Management Tab Logic */

let resourceProfiles = [];
window._resourceProfiles = resourceProfiles;
let resourceCurrentProfileId = "";

const RESOURCE_CATEGORY_LABELS = {
    land: '土地信息',
    water: '水域信息',
    farmhouse: '农房信息',
    farm: '田园农场',
    facility: '农业设施',
    demand: '需求信息'
};

const RESOURCE_PROFILE_FIELD_KEYS = new Set([
    'customer_name', 'phone', 'wechat_id', 'id_card', 'title', 'area', 'price', 'address', 'transaction_method'
]);

const RESOURCE_PRIVATE_FIELD_KEYS = new Set(['customer_name', 'phone', 'wechat_id', 'id_card']);

function maskResourcePhone(phone) {
    const raw = String(phone || '').trim();
    if (!raw || raw === '-') return '-';
    if (raw.includes('*')) return raw;
    if (/^1\d{10}$/.test(raw)) {
        return raw.substring(0, 3) + '****' + raw.substring(7);
    }
    if (raw.length >= 7) {
        return raw.substring(0, 3) + '****' + raw.substring(raw.length - 4);
    }
    return raw;
}

function maskResourceIdCard(idCard) {
    const raw = String(idCard || '').trim();
    if (!raw || raw === '-') return '-';
    if (raw.includes('*')) return raw;
    if (raw.length === 18) {
        return raw.substring(0, 6) + '********' + raw.substring(14);
    }
    if (raw.length === 15) {
        return raw.substring(0, 6) + '******' + raw.substring(12);
    }
    if (raw.length >= 8) {
        return raw.substring(0, 4) + '****' + raw.substring(raw.length - 4);
    }
    return raw;
}

function maskResourceWechat(wechat) {
    const raw = String(wechat || '').trim();
    if (!raw || raw === '-') return '-';
    if (raw.includes('*')) return raw;
    return raw.length > 4 ? raw.substring(0, 2) + '****' + raw.substring(raw.length - 2) : (raw.length > 2 ? raw.substring(0, 1) + '***' : raw);
}

const RESOURCE_COMMON_OPTION_HINTS = {
    customer_name: '文本',
    phone: '11位手机号',
    wechat_id: '微信号/微信ID',
    id_card: '18位身份证号',
    title: '文本标题',
    '产业类型': '多选标签',
    '产业用途': '多选标签',
    area: '亩 / 公顷 / 平方米',
    '流转主体': '个人、合作社、企业、村集体、其他',
    transaction_method: '出租、转让、合作、入股、托管、其他',
    address: '省/市/区/镇 + 详细地址',
    price: '出租租金：元/亩/年、元/公顷/年、元/平方米/年、元/套/年、元/间、元/整栋',
    '转让费（最低）': '整体转让最低价，单位：万元',
    '转让费（最高）': '整体转让最高价，单位：万元',
    '土地租金': '仅土地部分年租金，单位：元/亩/年',
    startYear: '示例：2012.10',
    endYear: '示例：2058.11',
    validUntil: '示例：2026.12'
};

const RESOURCE_CATEGORY_OPTION_HINTS = {
    land: {
        '产业类型': '基本农田、一般农田、园地、林地、草地、鱼塘、水库、荒地、农房等',
        '产业用途': '粮食、非粮食、水果花卉、药材、水产养殖、田园农场等',
        price: '元/亩/年、万元/亩等',
        '土质类型': '黑土、黄壤土、红壤土、沙土、粘土、沙壤土、其他',
        '地块形状': '规则方形、近似方形、长条形、三角形、其他',
        '平整度': '完全平整、缓坡、丘陵、山地、其他',
        '土质肥力': '一级、二级、三级、四级、其他',
        '道路情况': '水泥路、柏油路、砂石路、土路、无道路',
        '主干道距离': '1km以内、1-5km、10km以上',
        '通行条件': '挂车可达、农用货车可达、三轮车可达、人行山路、需要修路、其他',
        '水源保障': '雨水收集、自来水、地下水、蓄水池、提灌站、河流水、无水源等',
        '电力保障': '三相电、两相电、备用发电机、无电力',
        '排灌情况': '自流灌溉、提灌、喷灌、滴灌、微喷、无排灌、其他',
        '管理设施': '围栏、看护房、仓储设施、加工设备、监控覆盖、其他',
        '市场优势': '临近消费市场、交通便利、政策支持、其他',
        '交通优势': '临近高速出口、国道省道附近、旅游环线附近、其他',
        '地块分布': '集中连片、分散地块、部分集中、其他',
        '地形特点': '平地、缓坡地、丘陵、山地、河滩地、其他',
        '政策支持': '种植补贴、养殖补贴、贷款贴息、技术扶持'
    },
    water: {
        '产业类型': '水库、鱼塘、虾蟹塘、稻田、河流、湖泊、近海海域',
        '产业用途': '水产养殖、畜禽散养、田园农场、复合种养等',
        area: '亩',
        '水域类型': '水库、鱼塘、虾蟹塘、稻田、河流、湖泊、近海海域',
        '水源来源': '天然降水、山泉水、河流引水、水库供水、地下水、提灌、其他',
        '鱼塘/池塘个数': '数字，单位：个',
        '平均每个鱼塘面积': '数字，单位：亩',
        '平均水深': '数字，单位：米',
        '基础设施': '抬网、增氧设备、投喂设备、堤坝、进出水系统、监控全覆盖、其他',
        '配套设施': '管理房、仓储房、三相电、道路货车可通行、自来水、网络、其他',
        '适合用途': '鱼类养殖、虾蟹养殖、垂钓、生态观光、其他',
        '当前经营状况': '空闲、在养殖、部分养殖',
        '当前用途': '水产养殖、农业灌溉、休闲垂钓、生态保护、其他',
        '周边可利用土地面积': '0-5亩、5-10亩、10-20亩、20-50亩、50亩以上',
        '是否允许投喂饲料': '允许、不允许',
        '是否有养殖许可证': '有、无'
    },
    farmhouse: {
        '产业类型': '农房、独栋院落、联排农房等',
        area: '建筑面积，平方米',
        price: '元/套、元/间、元/整栋、元/平方米/年',
        '权属情况': '自有产权、承包使用、集体产权、其他',
        '房屋类型': '独栋院落、联排农房、安置农房、其他',
        '房屋结构': '框架、砖混、土木、其他',
        '房屋层数': '1层、2层、3层、4层、5层及以上',
        '建造年代': '2020年后、2010-2020年、2000-2010年、1990-2000年、1980年前',
        '房间数量': '1室、2室、3室、4室、5室、6室及以上',
        '房屋朝向': '朝南、朝北、朝东、朝西、东南、西南、东北、西北',
        '建筑面积': '平方米',
        '院落面积': '平方米',
        '可种土地面积': '亩',
        '可用鱼塘面积': '亩',
        '户型布局': '如：3室2厅1卫',
        '装修情况': '精装修、简单装修、毛坯',
        '家具家电': '床、沙发、餐桌、衣柜、电视、空调、冰箱、洗衣机、热水器、其他',
        '配套设施': '泉水、自来水、电、网络、燃气、暖气',
        '用途限制': '居住、民宿、仓储、加工厂',
        '房屋现状': '自住、空置、出租中',
        '环境特点': '独门独户、邻居良好、视野景观、停车方便',
        '周边设施': '学校、医院、集市、公路、车站、其他',
        '是否可改建': '可以、不可以'
    },
    farm: {
        '产业类型': '休闲农场、设施农业用地等',
        area: '总面积，亩',
        '权属情况': '私有、集体、国有、合作社、其他',
        '整体规划': '有规划、无规划、正在规划',
        '现有业态': '种植、养殖、加工、旅游、其他',
        '土地类型': '耕地、林地、草地、水域、其他',
        '通行条件': '挂车可达、农用货车可达、三轮车可达、人行山路、需要修路、其他',
        '水源保障': '雨水收集、自来水、地下水、蓄水池、提灌站、河流水、无水源等',
        '电力保障': '三相电、两相电、备用发电机、无电力',
        '种植区面积': '亩',
        '娱乐区面积': '平方米',
        '建筑区面积': '平方米',
        '设施设备': '住宿、餐饮、娱乐、教育、其他',
        '农场配套': '技术指导、资金支持、市场对接、其他',
        '客户群体': '家庭、团队、学生、其他',
        '目标用途': '盈利、教育、休闲、其他',
        '目前经营状况': '正常运营、暂停运营、建设中、筹备中、其他',
        '转让内容': '土地、房屋、设备、经营权、其他'
    },
    facility: {
        '产业类型': '大棚、温室、冷库、仓储等',
        area: '设施面积，亩/平方米',
        '设施类型': '大棚、温室、冷库、仓储、农机库房、加工厂、养殖场圈舍、物流基地、其他',
        '通行条件': '挂车可达、农用货车可达、三轮车可达、人行山路、需要修路、其他',
        '水源保障': '雨水收集、自来水、地下水、蓄水池、提灌站、河流水、无水源等',
        '电力保障': '三相电、两相电、备用发电机、无电力',
        '配套设施': '水电齐全、道路通畅、排水通畅、环保设施、网络覆盖、宿舍、办公楼',
        '环境条件': '如：靠近高速公路、距县城10公里等',
        '当前使用状态': '闲置、使用中、部分使用、待改造、其他',
        '适合产业类型': '种植、养殖、加工、仓储物流、观光农业、其他',
        '可改造性': '完好可直接使用、需简单维修、需大规模改造、其他',
        '温室/大棚类型': '单体、连栋',
        '温室/大棚骨架材料': '竹木、钢架、铝合金、砖土',
        '温室/大棚覆盖材料': '塑料薄膜、玻璃温室、阳光板、塑料中空板',
        '温室/大棚顶高': '米',
        '温室/大棚肩高': '米',
        '温室/大棚个数': '个',
        '温室/大棚跨度': '米',
        '温室/大棚配置': '通风、温控、遮阳、加热、灌溉、补光、苗床、种植槽、其他',
        '温室/大棚既往种植作物': '如：叶菜、瓜果等',
        '温室/大棚适合种植类型': '高档果蔬、育苗、花卉、食用菌、观光采摘、其他',
        '温室/大棚已使用年限': '年',
        '冷库类型': '配送型冷库、生产型冷库、气调冷库、速冻库、储藏型冷库、其他',
        '冷库容量': '吨、立方米、平方米',
        '冷库温度范围': '最低至最高℃',
        '冷库制冷方式': '涡旋式压缩机、活塞式压缩机、螺杆式压缩机、风冷/水冷/蒸发冷冷凝器、其他',
        '标准化圈舍数量': '栋',
        '可一次养殖数量': '头、只、羽、尾、亩',
        '自动化水平': '喂料、清粪、温控'
    },
    demand: {
        '需求资源类型': '土地需求、水域需求、农房需求、农场需求、设施需求、其他需求',
        '需土地类型': '基本农田、一般农田、园地、林地、草地、荒地等',
        '期望区域': '省/市/区，可多选或备注',
        '需求面积': '亩、平方米、公顷',
        '需使用年限': '年',
        '预算范围': '金额/区间',
        '计划用途': '粮食、蔬菜、水果、药材、林业、水产、养殖、其他',
        '设施要求': '通水、通电、通路、网络、冷链、宿舍、办公楼、其他',
        '设施要求其他': '选择“其他”时补充',
        '环境条件要求': '如：靠近交通要道，距市区20公里内',
        '政策/环保要求': '无要求、环保达标、符合规划、其他',
        '合作模式': '独资、合资、合作、其他',
        '紧急程度': '紧急、一般、长期'
    }
};

const RESOURCE_MISSING_FIELD_ALIASES = new Map([
    ['客户全名', '姓名'],
    ['客户姓名', '姓名'],
    ['联系方式', '联系电话'],
    ['联系电话', '联系电话'],
    ['交易方式', '流转/交易方式'],
    ['交易方式/流转方式', '流转/交易方式'],
    ['交易方式（流转/出租/转让等）', '流转/交易方式'],
    ['交易方式（出租/转让/流转等）', '流转/交易方式'],
    ['具体交易方式', '流转/交易方式'],
    ['流转方式', '流转/交易方式'],
    ['是否可转让或出租', '流转/交易方式'],
    ['租期或转让年限', '权证终止年月'],
    ['流转期限或接手时间是否可协商', '信息有效期限'],
    ['完整省市区镇及详细地址', '完整地址'],
    ['资源具体地址', '完整地址'],
    ['资源详细地址', '完整地址'],
    ['资源具体位置', '完整地址'],
    ['所在地址', '完整地址'],
    ['设施所在地址', '完整地址'],
    ['大棚详细地址', '完整地址'],
    ['具体地址', '完整地址'],
    ['报价', '价格'],
    ['大棚报价', '价格'],
    ['租金计价单位', '价格'],
    ['面积规模', '面积/规模'],
    ['设施面积', '面积/规模'],
    ['大棚数量及面积', '面积/规模'],
    ['大棚数量', '温室/大棚个数'],
    ['每个大棚长度和规格', '温室/大棚跨度'],
    ['大棚数量及规格', '温室/大棚个数'],
    ['大棚结构及配套设施', '温室/大棚配置'],
    ['大棚结构及配套设备详情', '温室/大棚配置'],
    ['大棚结构及现状', '温室/大棚配置'],
    ['大棚设施详情', '温室/大棚配置'],
    ['大棚设施完整情况', '温室/大棚配置'],
    ['大棚设施现状及配套情况', '温室/大棚配置'],
    ['大棚建设完成情况', '当前使用状态'],
    ['大棚建设完成情况', '当前使用状态'],
    ['设施完整度', '当前使用状态'],
    ['设施完整度及完好情况', '当前使用状态'],
    ['设施权属情况', '设施权属信息'],
    ['设施权属/可交易状态', '设施权属信息'],
    ['产权或使用权情况', '设施权属信息'],
    ['土地/大棚权属及剩余租期', '设施权属信息'],
    ['土质类型', '土质类型'],
    ['水电配套情况', '水源保障'],
    ['水源和电力情况', '水源保障'],
    ['道路和装卸条件', '通行条件'],
    ['紧急程度', '紧急程度'],
    ['客户核心意向', '客户意向'],
    ['客户具体意向', '客户意向'],
    ['客户真实意向', '客户意向'],
    ['客户意向', '客户意向'],
    ['微信聊天原文', '聊天原文'],
    ['聊天原文', '聊天原文']
]);

const RESOURCE_COMMON_FIELDS = [
    { key: 'customer_name', label: '姓名', question: '您这边方便留一下完整称呼吗？' },
    { key: 'phone', label: '联系电话', question: '方便留一个联系电话吗？' },
    { key: 'wechat_id', label: '微信号', aliases: ['微信号', '微信ID'], question: '方便确认一下您的微信号吗？' },
    { key: 'id_card', label: '身份证号', question: '为了保障您的合法权益并确保资源发布真实有效，方便时请补充一下身份证号。' },
    { key: 'title', label: '标题', question: '这个资源标题怎么写更准确？' },
    { key: '产业类型', label: '产业类型', aliases: ['资源类型'], question: '这个资源具体属于哪种产业类型？' },
    { key: '产业用途', label: '产业用途', aliases: ['资源用途'], question: '这个资源适合哪些产业用途？' },
    { key: 'area', label: '面积/规模', question: '面积或规模大概是多少？' },
    { key: '流转主体', label: '流转主体', question: '流转主体是个人、合作社、企业还是村集体？' },
    { key: 'transaction_method', label: '流转/交易方式', question: '是出租、转让、合作、入股、托管，还是其他方式？' },
    { key: 'address', label: '完整地址', aliases: ['fullAddress', 'detailAddress', '资源/需求地址'], question: '具体位置或定位方便发我一下吗？' },
    { key: 'price', label: '价格/出租租金', aliases: ['价格', '租金', '出租租金'], question: '出租租金或价格大概怎么定？（例如：元/亩/年、元/套/年）' },
    { key: '转让费（最低）', label: '转让费（最低）', aliases: ['转让费最低', 'minTransferFee'], question: '如果整体转让，最低多少万元可以谈？' },
    { key: '转让费（最高）', label: '转让费（最高）', aliases: ['转让费最高', 'maxTransferFee'], question: '整体转让的最高预期是多少万元？' },
    { key: '土地租金', label: '土地租金', aliases: ['landRent'], question: '土地租金是多少？（元/亩/年）' },
    { key: 'startYear', label: '权证起始年月', question: '权证或合同起始时间是哪年哪月？' },
    { key: 'endYear', label: '权证终止年月', question: '权证或合同到期时间是哪年哪月？' },
    { key: 'validUntil', label: '信息有效期限', question: '这条信息有效到什么时候？' },
    { key: '建议适种模型', label: '建议适种模型', aliases: ['适种作物', '生产模型', '推荐种植'], question: '根据土壤排灌条件，建议优先适种哪些高产或高附加值作物？' },
    { key: '基础工程成本测算', label: '基础工程成本测算', aliases: ['整地投入', '滴灌改造费', '前期亩均成本'], question: '前期整地、滴灌铺设及排灌管网每亩预计投入多少？' },
    { key: '合规备案状态', label: '合规备案状态', aliases: ['流转备案', '确权凭证', '合规背书'], question: '土地是否已通过村集体确权决议与乡镇农村产权流转备案？' }
];

const RESOURCE_CATEGORY_FIELDS = {
    land: [
        { key: '土质类型', label: '土质类型', question: '土质大概是什么类型？' },
        { key: '地块形状', label: '地块形状', question: '地块形状规整吗？' },
        { key: '平整度', label: '平整度', question: '地块平整度怎么样？' },
        { key: '土质肥力', label: '土质肥力', question: '土质肥力大概属于什么水平？' },
        { key: '道路情况', label: '道路情况', aliases: ['通行条件'], question: '货车或农机通行条件怎么样？' },
        { key: '主干道距离', label: '主干道距离', question: '距离主干道大概多远？' },
        { key: '通行条件', label: '通行条件', aliases: ['道路情况'], question: '挂车、农用货车或三轮车能否到达？' },
        { key: '水源保障', label: '水源保障', aliases: ['水源来源'], question: '水源和灌溉条件怎么样？' },
        { key: '电力保障', label: '电力保障', question: '有没有电力或三相电？' },
        { key: '排灌情况', label: '排灌情况', question: '排水和灌溉是否方便？' },
        { key: '管理设施', label: '管理设施', question: '有没有管理房、围栏或看护设施？' },
        { key: '市场优势', label: '市场优势', question: '这个地块有什么市场或区位优势？' },
        { key: '交通优势', label: '交通优势', question: '交通方面有什么优势？' },
        { key: '地块分布', label: '地块分布', question: '地块是集中连片还是分散？' },
        { key: '地形特点', label: '地形特点', question: '地形主要是平地、缓坡还是丘陵山地？' },
        { key: '政策支持', label: '政策支持', question: '有没有相关补贴或政策支持？' }
    ],
    water: [
        { key: '水域类型', label: '水域类型', question: '水域类型是鱼塘、水库、河流还是其他？' },
        { key: '水源来源', label: '水源来源', question: '水源主要来自哪里？' },
        { key: '鱼塘/池塘个数', label: '鱼塘/池塘个数', aliases: ['鱼塘个数'], question: '鱼塘或池塘一共有几个？' },
        { key: '平均每个鱼塘面积', label: '平均每个鱼塘面积', question: '平均每个鱼塘面积大概多少亩？' },
        { key: '平均水深', label: '平均水深', question: '平均水深大概多少？' },
        { key: '基础设施', label: '基础设施', aliases: ['增氧设备', '投喂设备', '增氧投喂'], question: '有没有增氧、投喂、堤坝、进出水系统等基础设施？' },
        { key: '配套设施', label: '配套设施', question: '有没有管理房、三相电、道路、自来水或网络？' },
        { key: '适合用途', label: '适合用途', question: '适合鱼类养殖、虾蟹养殖、垂钓还是观光？' },
        { key: '当前经营状况', label: '当前经营状况', question: '目前是空闲、在养殖还是部分养殖？' },
        { key: '当前用途', label: '当前用途', question: '当前主要用途是什么？' },
        { key: '周边可利用土地面积', label: '周边可利用土地面积', question: '周边可利用土地大概有多少？' },
        { key: '是否允许投喂饲料', label: '是否允许投喂饲料', question: '是否允许投喂饲料？' },
        { key: '是否有养殖许可证', label: '是否有养殖许可证', aliases: ['养殖证'], question: '是否有养殖许可证？' }
    ],
    farmhouse: [
        { key: '权属情况', label: '权属情况', question: '房屋权属或手续是否清楚？' },
        { key: '房屋类型', label: '房屋类型', question: '房屋类型是独栋院落、联排农房还是其他？' },
        { key: '房屋结构', label: '房屋结构', question: '房屋是什么结构？' },
        { key: '房屋层数', label: '房屋层数', aliases: ['层数'], question: '房屋一共几层？' },
        { key: '建造年代', label: '建造年代', question: '大概哪年建的？' },
        { key: '房间数量', label: '房间数量', question: '房间数量是多少？' },
        { key: '房屋朝向', label: '房屋朝向', aliases: ['朝向'], question: '房屋朝向是哪边？' },
        { key: '建筑面积', label: '建筑面积', question: '建筑面积大概多少平方米？' },
        { key: '院落面积', label: '院落面积', question: '院落面积大概多少？' },
        { key: '可种土地面积', label: '可种土地面积', question: '院内或周边可种土地面积大概多少？' },
        { key: '可用鱼塘面积', label: '可用鱼塘面积', question: '有没有可用鱼塘，面积大概多少？' },
        { key: '户型布局', label: '户型布局', question: '户型布局是几室几厅几卫？' },
        { key: '装修情况', label: '装修情况', aliases: ['装修配套'], question: '装修情况是精装、简装还是毛坯？' },
        { key: '家具家电', label: '家具家电', question: '家具家电配套有哪些？' },
        { key: '配套设施', label: '配套设施', question: '水、电、网络、燃气等配套是否齐全？' },
        { key: '用途限制', label: '用途限制', question: '用途上有没有限制？' },
        { key: '房屋现状', label: '房屋现状', question: '目前是自住、空置还是出租中？' },
        { key: '环境特点', label: '环境特点', question: '周边环境和停车情况怎么样？' },
        { key: '周边设施', label: '周边设施', question: '周边学校、医院、集市、公路等配套怎么样？' },
        { key: '是否可改建', label: '是否可改建', question: '房屋是否可以改建？' }
    ],
    farm: [
        { key: '权属情况', label: '权属情况', question: '农场权属情况是私有、集体、国有还是其他？' },
        { key: '整体规划', label: '整体规划', question: '整体规划或功能分区有吗？' },
        { key: '现有业态', label: '现有业态', question: '目前主要业态是什么？' },
        { key: '土地类型', label: '土地类型', question: '农场包含哪些土地类型？' },
        { key: '通行条件', label: '通行条件', aliases: ['道路情况'], question: '通行条件怎么样？' },
        { key: '水源保障', label: '水源保障', question: '水源保障情况怎么样？' },
        { key: '电力保障', label: '电力保障', question: '电力保障情况怎么样？' },
        { key: '种植区面积', label: '种植区面积', question: '种植区面积大概多少？' },
        { key: '娱乐区面积', label: '娱乐区面积', question: '娱乐区面积大概多少？' },
        { key: '建筑区面积', label: '建筑区面积', question: '建筑或配套区面积大概多少？' },
        { key: '设施设备', label: '设施设备', aliases: ['休闲配套'], question: '住宿、餐饮、娱乐、教育等设施设备有哪些？' },
        { key: '农场配套', label: '农场配套', question: '有没有技术指导、资金支持或市场对接？' },
        { key: '客户群体', label: '客户群体', question: '主要客户群体是哪类？' },
        { key: '目标用途', label: '目标用途', question: '目标用途是盈利、教育、休闲还是其他？' },
        { key: '目前经营状况', label: '目前经营状况', aliases: ['运营状态'], question: '目前是否在正常经营？' },
        { key: '转让内容', label: '转让内容', question: '转让内容包含土地、房屋、设备还是经营权？' }
    ],
    facility: [
        { key: '设施类型', label: '设施类型', aliases: ['设施要求', '温室大棚', '冷库设施', '养殖圈舍'], question: '设施具体是哪类，大棚、冷库还是圈舍？' },
        { key: '通行条件', label: '通行条件', aliases: ['道路情况'], question: '车辆通行和装卸条件怎么样？' },
        { key: '水源保障', label: '水源保障', question: '水源保障情况怎么样？' },
        { key: '电力保障', label: '电力保障', question: '电力保障情况怎么样？' },
        { key: '配套设施', label: '配套设施', aliases: ['水电配套'], question: '水电、道路、排水、网络、宿舍办公等配套有哪些？' },
        { key: '环境条件', label: '环境条件', question: '周边环境和区位条件怎么样？' },
        { key: '当前使用状态', label: '当前使用状态', aliases: ['使用状态'], question: '目前设施是否还在正常使用？' },
        { key: '适合产业类型', label: '适合产业类型', question: '适合种植、养殖、加工、仓储还是其他？' },
        { key: '可改造性', label: '可改造性', question: '设施完好可用还是需要维修改造？' },
        { key: '温室/大棚类型', label: '温室/大棚类型', facilitySubtype: 'greenhouse', question: '大棚是单体还是连栋？' },
        { key: '温室/大棚骨架材料', label: '温室/大棚骨架材料', facilitySubtype: 'greenhouse', aliases: ['骨架材料'], question: '大棚骨架是什么材料？' },
        { key: '温室/大棚覆盖材料', label: '温室/大棚覆盖材料', facilitySubtype: 'greenhouse', aliases: ['覆盖材料'], question: '覆盖材料是薄膜、玻璃还是阳光板？' },
        { key: '温室/大棚顶高', label: '温室/大棚顶高', facilitySubtype: 'greenhouse', aliases: ['顶高肩高'], question: '顶高大概多少米？' },
        { key: '温室/大棚肩高', label: '温室/大棚肩高', facilitySubtype: 'greenhouse', aliases: ['顶高肩高'], question: '肩高大概多少米？' },
        { key: '温室/大棚个数', label: '温室/大棚个数', facilitySubtype: 'greenhouse', question: '大棚一共有多少个？' },
        { key: '温室/大棚跨度', label: '温室/大棚跨度', facilitySubtype: 'greenhouse', aliases: ['跨度'], question: '跨度大概多少米？' },
        { key: '温室/大棚配置', label: '温室/大棚配置', facilitySubtype: 'greenhouse', question: '通风、温控、遮阳、灌溉等配置有哪些？' },
        { key: '温室/大棚既往种植作物', label: '温室/大棚既往种植作物', facilitySubtype: 'greenhouse', question: '之前主要种过哪些作物？' },
        { key: '温室/大棚适合种植类型', label: '温室/大棚适合种植类型', facilitySubtype: 'greenhouse', question: '适合种植哪些类型？' },
        { key: '温室/大棚已使用年限', label: '温室/大棚已使用年限', facilitySubtype: 'greenhouse', question: '大棚已经使用多少年？' },
        { key: '冷库类型', label: '冷库类型', facilitySubtype: 'coldstorage', question: '冷库类型是什么？' },
        { key: '冷库容量', label: '冷库容量', facilitySubtype: 'coldstorage', question: '冷库容量大概多少？' },
        { key: '冷库温度范围', label: '冷库温度范围', facilitySubtype: 'coldstorage', question: '冷库温度范围是多少？' },
        { key: '冷库制冷方式', label: '冷库制冷方式', facilitySubtype: 'coldstorage', question: '冷库制冷方式是什么？' },
        { key: '标准化圈舍数量', label: '标准化圈舍数量', facilitySubtype: 'shed', question: '标准化圈舍有多少栋？' },
        { key: '可一次养殖数量', label: '可一次养殖数量', facilitySubtype: 'shed', question: '可一次养殖数量大概多少？' },
        { key: '自动化水平', label: '自动化水平', facilitySubtype: 'shed', question: '喂料、清粪、温控等自动化水平怎么样？' }
    ],
    demand: [
        { key: '需求主题', label: '需求主题', aliases: ['title'], question: '您主要想找哪类资源？' },
        { key: '需求资源类型', label: '需求资源类型', question: '需求资源类型是土地、水域、农房、农场、设施还是其他？' },
        { key: '需土地类型', label: '需土地类型', question: '需要哪类土地或资源？' },
        { key: '期望区域', label: '期望区域', aliases: ['目标区域', 'address'], question: '希望在哪个区域找？' },
        { key: '需求面积', label: '需求面积', aliases: ['面积要求', 'area'], question: '面积大概需要多大？' },
        { key: '需使用年限', label: '需使用年限', question: '需要使用多少年？' },
        { key: '预算范围', label: '预算范围', aliases: ['price'], question: '预算或价格范围大概是多少？' },
        { key: '计划用途', label: '计划用途', question: '计划用于种植、养殖还是其他用途？' },
        { key: '设施要求', label: '设施要求', aliases: ['水源保障', '道路情况', '通行条件'], question: '对水电、道路、大棚等设施有什么要求？' },
        { key: '设施要求其他', label: '设施要求其他', question: '除已选设施外，还有其他特殊要求吗？' },
        { key: '环境条件要求', label: '环境条件要求', aliases: ['环境条件'], question: '对周边环境或交通有什么要求？' },
        { key: '政策/环保要求', label: '政策/环保要求', question: '政策或环保方面有什么要求？' },
        { key: '合作模式', label: '合作模式', question: '希望采用独资、合资还是合作模式？' },
        { key: '紧急程度', label: '紧急程度', question: '大概希望什么时候落实？' }
    ]
};

async function initResourceManagementTab() {
    console.log("Resource management tab initialized");
    await refreshResourceProfiles();
    loadResourceBitableTables();
    renderResourceCollectionProgress();
}

function onResourceScreenshotSelected() {
    // 兼容旧调用点：新版四类分口上传，走 onResourceCategoryFilesSelected
    console.warn('onResourceScreenshotSelected 已废弃，使用四类分口上传');
}

// ========== 四类分口上传：合并成同一批交给后端 ==========
// 每个入口按下时把文件塞进 __resourceUploadQueue 里，
// 上传时统一 flush；这样后端仍走既有的 upload_media_batch，
// 但每份文件的分类由入口按钮固定，不再让操作员在下拉里挑选。
if (typeof window.__resourceUploadQueue === 'undefined') {
    // 每个 item: { file, category }
    window.__resourceUploadQueue = [];
}

function onResourceCategoryFilesSelected(category) {
    const inputMap = {
        business: 'resourceUploadBusiness',
        sensitive_chat: 'resourceUploadChat',
        sensitive_id: 'resourceUploadId',
        sensitive_contract: 'resourceUploadContract'
    };
    const inputId = inputMap[category];
    const input = document.getElementById(inputId);
    if (!input || !input.files || !input.files.length) return;
    const files = Array.from(input.files);
    files.forEach(file => {
        window.__resourceUploadQueue.push({ file, category });
    });
    // 允许同一分类多次选择 → 追加，input 置空以支持再次选择同名文件
    input.value = '';
    renderResourceUploadQueue();
}

function renderResourceUploadQueue() {
    const section = document.getElementById('fileClassificationSection');
    const list = document.getElementById('fileClassificationList');
    const fileNameLabel = document.getElementById('resourceFileName');
    const counterMap = {
        business: 'resourceCountBusiness',
        sensitive_chat: 'resourceCountChat',
        sensitive_id: 'resourceCountId',
        sensitive_contract: 'resourceCountContract'
    };
    // 待上传队列里的四类计数
    const pending = { business: 0, sensitive_chat: 0, sensitive_id: 0, sensitive_contract: 0 };
    window.__resourceUploadQueue.forEach(item => { pending[item.category] = (pending[item.category] || 0) + 1; });

    // 已入库计数：来自当前档案 media_files（含从小程序自动下载的媒体）
    const current = getActiveResourceProfile ? getActiveResourceProfile() : null;
    const stored = { business: 0, sensitive_chat: 0, sensitive_id: 0, sensitive_contract: 0 };
    if (current && Array.isArray(current.media_files)) {
        current.media_files.forEach(m => {
            const c = (m && m.classification) || 'business';
            if (stored[c] !== undefined) stored[c] += 1;
        });
    }

    const defaults = {
        business: '可发布素材，不做 OCR',
        sensitive_chat: 'OCR 抠客户 / 面积 / 意向',
        sensitive_id: 'OCR 抠证件号，仅本地留存',
        sensitive_contract: 'OCR 抠权属 / 年限，仅本地'
    };
    Object.keys(counterMap).forEach(cat => {
        const el = document.getElementById(counterMap[cat]);
        if (!el) return;
        const parts = [];
        if (stored[cat]) parts.push(`<span style="color:#94a3b8">已入库 ${stored[cat]}</span>`);
        if (pending[cat]) parts.push(`<span style="color:#4ade80; font-weight:700">待上传 ${pending[cat]}</span>`);
        safeSetHTML(el, parts.length ? parts.join(' ｜ ') : defaults[cat]);
    });

    const total = window.__resourceUploadQueue.length;
    const uploadBtn = document.getElementById('resourceUploadBtn');
    const uploadStatus = document.getElementById('resourceUploadStatus');

    if (!total) {
        if (section) section.style.display = 'none';
        if (fileNameLabel) {
            const storedTotal = stored.business + stored.sensitive_chat + stored.sensitive_id + stored.sensitive_contract;
            fileNameLabel.textContent = storedTotal
                ? `当前档案（已建档）已归档 ${storedTotal} 个媒体。如需追加素材，请点击上方入口选择新文件后再合并上传。`
                : '按类别分别上传，同一客户的所有素材会合并成 1 档；敏感文件绝不对外发布';
        }
        if (uploadBtn) {
            uploadBtn.textContent = '合并上传并建档（请先选文件）';
            uploadBtn.style.opacity = '0.65';
        }
        if (uploadStatus && (!uploadStatus.textContent || uploadStatus.textContent === '解析中...')) {
            uploadStatus.textContent = '待选文件';
            uploadStatus.className = 'status info';
        }
        return;
    }
    if (uploadBtn) {
        uploadBtn.textContent = `🚀 合并上传并建档（已选 ${total} 个）`;
        uploadBtn.style.opacity = '1';
    }
    if (uploadStatus) {
        uploadStatus.textContent = `待上传 (${total})`;
        uploadStatus.className = 'status warning';
    }
    if (fileNameLabel) fileNameLabel.textContent = `待上传合计 ${total} 个文件：对外展示 ${pending.business}，聊天 ${pending.sensitive_chat}，证件 ${pending.sensitive_id}，合同 ${pending.sensitive_contract}`;
    if (section) section.style.display = 'block';
    const badge = {
        business: '<span style="color:#86efac">🖼️ 对外展示</span>',
        sensitive_chat: '<span style="color:#93c5fd">💬 聊天</span>',
        sensitive_id: '<span style="color:#c4b5fd">🆔 证件</span>',
        sensitive_contract: '<span style="color:#fbbf24">📄 合同</span>'
    };
    if (list) {
        safeSetHTML(list, window.__resourceUploadQueue.map((item, idx) => `
            <div style="display:flex; align-items:center; justify-content:space-between; gap:8px; padding:6px 8px; border-radius:6px; background:rgba(0,0,0,0.2); font-size:11px">
                <span style="flex:1; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; color:#e2e8f0">${escapeHtml(item.file.name)}</span>
                <span>${badge[item.category] || item.category}</span>
                <button onclick="removeResourceUploadItem(${idx})" style="background:transparent; border:none; color:#f87171; cursor:pointer; font-size:14px">×</button>
            </div>
        `).join(''));
    }
}

function removeResourceUploadItem(idx) {
    if (!Array.isArray(window.__resourceUploadQueue)) return;
    if (idx < 0 || idx >= window.__resourceUploadQueue.length) return;
    window.__resourceUploadQueue.splice(idx, 1);
    renderResourceUploadQueue();
}

function clearResourceUploadQueue() {
    window.__resourceUploadQueue = [];
    renderResourceUploadQueue();
}

function resourceStatusBadge(status) {
    const raw = String(status || '待同步').trim();
    if (raw.includes('已同步')) {
        return `<span style="display:inline-flex; align-items:center; gap:5px; padding:4px 10px; border-radius:999px; background:rgba(74,222,128,0.1); border:1px solid rgba(74,222,128,0.3); color:#4ade80; font-size:11px; font-weight:600"><span style="width:6px; height:6px; border-radius:50%; background:#4ade80"></span>飞书已同步</span>`;
    }
    if (raw.includes('失败') || raw.includes('The attachment') || raw.includes('error')) {
        return `<span title="${escapeHtml(raw)}" style="display:inline-flex; align-items:center; gap:5px; padding:4px 10px; border-radius:999px; background:rgba(251,191,36,0.1); border:1px solid rgba(251,191,36,0.25); color:#fbbf24; font-size:11px; cursor:help"><span style="width:6px; height:6px; border-radius:50%; background:#fbbf24"></span>本地已存 · 飞书附件未绑定</span>`;
    }
    return `<span style="display:inline-flex; align-items:center; gap:5px; padding:4px 10px; border-radius:999px; background:rgba(148,163,184,0.1); border:1px solid rgba(148,163,184,0.2); color:#94a3b8; font-size:11px">${escapeHtml(raw)}</span>`;
}

function resourceCompletenessBar(value, label = '') {
    const pct = Math.max(0, Math.min(Number(value || 0), 100));
    const color = pct >= 80 ? '#4ade80' : (pct >= 50 ? '#fbbf24' : '#f87171');
    return `
        <div style="min-width:120px">
            <div style="display:flex; align-items:center; gap:8px">
                <div style="height:6px; flex:1; background:#1f2937; border-radius:99px; overflow:hidden">
                    <div style="height:100%; width:${pct}%; background:${color}"></div>
                </div>
                <b style="color:${color}; font-size:11px">${pct}%</b>
            </div>
            ${label ? `<div style="font-size:10px; color:var(--dim); margin-top:4px">${escapeHtml(label)}</div>` : ''}
        </div>
    `;
}

function renderResourceCurrentProfile(profile) {
    const el = document.getElementById('resourceCurrentProfile');
    if (!el) return;
    if (!profile) {
        resourceCurrentProfileId = null;
        localStorage.removeItem('agri_last_resource_profile_id');
        safeSetHTML(el, `<div style="height:320px; display:flex; align-items:center; justify-content:center; color:var(--dim); text-align:center">等待截图解析结果</div>`);
        return;
    }
    resourceCurrentProfileId = profile.id;
    localStorage.setItem('agri_last_resource_profile_id', profile.id);
    const categorySelect = document.getElementById('resourceCategorySelect');
    if (categorySelect && profile.category && !categorySelect.value) {
        categorySelect.value = profile.category;
    }
    const displayMissingFields = getDisplayMissingFields(profile);
    const missing = displayMissingFields.items.map(x => `<span style="display:inline-flex; align-items:center; gap:4px; padding:3px 9px; border-radius:6px; background:rgba(251,191,36,0.08); border:1px solid rgba(251,191,36,0.22); color:#fbbf24; font-size:11px"><span style="font-size:10px">❓</span>${escapeHtml(x)}</span>`).join('') || '<span style="color:#4ade80; font-size:12px">✨ 核心要素齐全，已达可对接发布标准</span>';
    const raw = escapeHtml(profile.raw_chat_text || profile.intent || '');
    const mediaCount = (profile.media_paths || []).length || (profile.screenshot_path ? 1 : 0);
    safeSetHTML(el, `
        <div style="background:linear-gradient(135deg, rgba(30,58,138,0.2), rgba(15,23,42,0.45)); border:1px solid rgba(56,189,248,0.2); border-radius:12px; padding:14px 16px; margin-bottom:14px; box-shadow:0 4px 16px rgba(0,0,0,0.2)">
            <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:12px; flex-wrap:wrap">
                <div>
                    <div style="display:flex; align-items:center; gap:8px; margin-bottom:6px">
                        <span style="font-family:monospace; background:rgba(16,185,129,0.15); color:#86efac; border:1px solid rgba(16,185,129,0.3); padding:2px 8px; border-radius:6px; font-size:12px; font-weight:700">${escapeHtml(profile.ylh_id)}</span>
                        <span style="background:rgba(56,189,248,0.12); color:#38bdf8; border:1px solid rgba(56,189,248,0.25); padding:2px 8px; border-radius:6px; font-size:11px; font-weight:600">${escapeHtml(profile.category_label || '需求信息')}</span>
                        <span style="color:#94a3b8; font-size:11px">📁 ${mediaCount || 1} 个素材</span>
                    </div>
                    <div style="font-size:19px; font-weight:800; color:#f8fafc; letter-spacing:0.3px">${escapeHtml(profile.customer_name)} <span style="font-size:14px; font-weight:600; color:#cbd5e1; margin-left:6px">${escapeHtml(profile.title)}</span></div>
                </div>
                <div>
                    ${resourceStatusBadge(profile.feishu_status)}
                </div>
            </div>
        </div>
        <div style="display:grid; grid-template-columns:repeat(4,1fr); gap:10px; margin-bottom:14px">
            ${resourceMiniField('联系电话', profile.phone, '📞', 1, true, 'phone')}
            ${resourceMiniField('微信号码', profile.wechat_id, '💬', 1, true, 'wechat_id')}
            ${resourceMiniField('意向面积', profile.area, '📐')}
            ${resourceMiniField('价格/预算', profile.price || '面议/未提及', '💰')}
            ${resourceMiniField('期望区位/地址', profile.address, '📍', 4)}
        </div>
        <div style="background:rgba(255,255,255,0.025); border-left:3px solid #38bdf8; border-radius:4px 8px 8px 4px; padding:10px 14px; margin-bottom:14px; font-size:13px; line-height:1.6; color:#e2e8f0">
            <div style="font-size:11px; color:#94a3b8; font-weight:700; margin-bottom:4px">🎯 核心意向与特征提炼</div>
            <div>${escapeHtml(profile.intent || '暂无摘要')}</div>
        </div>
        <details style="border:1px solid rgba(255,255,255,0.06); border-radius:8px; padding:8px 12px; background:rgba(0,0,0,0.12); margin-bottom:14px">
            <summary style="cursor:pointer; color:#60a5fa; font-size:12px; font-weight:600">💬 查看微信聊天 OCR 原文流水</summary>
            <pre style="white-space:pre-wrap; word-break:break-word; color:#94a3b8; margin-top:8px; font-family:inherit; font-size:11px; line-height:1.5">${raw || '未识别到聊天原文'}</pre>
        </details>
        <div style="background:rgba(0,0,0,0.15); border:1px solid rgba(255,255,255,0.06); border-radius:10px; padding:12px; margin-bottom:14px">
            <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:8px">
                <div style="font-size:12px; font-weight:700; color:#cbd5e1; display:flex; align-items:center; gap:6px">
                    <span>📋 待确认与补充字段</span>
                    <span style="font-size:11px; color:var(--dim); font-weight:400">（已录入要素已智能滤除）</span>
                </div>
                ${displayMissingFields.items.length === 0 ? '<span style="color:#4ade80; font-size:11px; font-weight:600">✨ 核心字段已齐全</span>' : ''}
            </div>
            <div id="resourceMissingPills" style="display:flex; flex-wrap:wrap; gap:6px">${missing}</div>
        </div>
        <div style="border:1px solid rgba(59,130,246,0.25); border-radius:10px; padding:12px; background:linear-gradient(145deg, rgba(59,130,246,0.04), rgba(0,0,0,0.12)); margin-bottom:14px">
            <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; margin-bottom:8px">
                <div style="font-size:13px; font-weight:700; color:#93c5fd; display:flex; align-items:center; gap:5px">
                    <span>💬 商务跟进沟通推荐话术</span>
                    <span style="font-size:11px; color:#64748b; font-weight:400">（按待补要点智能生成）</span>
                </div>
                <button class="btn btn-secondary" onclick="copyResourceQuestionScript()" style="padding:4px 10px; font-size:11px">📋 复制话术</button>
            </div>
            <textarea id="resourceQuestionScript" readonly style="width:100%; min-height:82px; background:rgba(0,0,0,0.3); border:1px solid rgba(255,255,255,0.08); border-radius:8px; color:#f1f5f9; font-size:12px; line-height:1.5; padding:10px; resize:vertical">请选择建档类型后生成话术。</textarea>
        </div>
        <div style="border:1px solid rgba(255,255,255,0.06); border-radius:10px; padding:12px; background:rgba(0,0,0,0.12); margin-bottom:14px">
            <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; margin-bottom:8px">
                <div style="font-size:13px; font-weight:700; color:#e2e8f0">📄 资源 / 需求全景介绍文案</div>
                <div style="display:flex; gap:6px">
                    <button class="btn btn-secondary" onclick="generateResourceDetailText('${escapeHtml(profile.id)}')" style="padding:4px 10px; font-size:11px">🔄 刷新生成</button>
                    <button class="btn btn-secondary" onclick="copyResourceDetailText('resourceCurrentDetailText')" style="padding:4px 10px; font-size:11px">📋 复制文案</button>
                </div>
            </div>
            <textarea id="resourceCurrentDetailText" readonly style="width:100%; min-height:100px; background:rgba(0,0,0,0.25); border:1px solid var(--border); border-radius:8px; color:#cbd5e1; font-size:12px; line-height:1.5; padding:10px; resize:vertical">${escapeHtml(buildResourceDetailText(profile))}</textarea>
        </div>
        <div style="border:1px solid rgba(251,191,36,0.25); border-radius:10px; padding:12px; background:linear-gradient(145deg, rgba(251,191,36,0.03), rgba(0,0,0,0.12)); margin-bottom:14px" id="resourcePlansSection_${escapeHtml(profile.id)}">
            <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; margin-bottom:8px; flex-wrap:wrap">
                <div style="font-size:13px; font-weight:700; color:#fbbf24">🎬 资源短视频全案（标题 / 口播 / 话题）</div>
                <div style="display:flex; gap:6px; align-items:center; flex-wrap:wrap">
                    <label style="font-size:11px; color:var(--dim)">生成数量</label>
                    <input id="resourcePlanCount_${escapeHtml(profile.id)}" type="number" min="1" max="20" value="6" style="width:54px; padding:3px 6px; background:rgba(0,0,0,0.28); border:1px solid var(--border); border-radius:6px; color:var(--text); font-size:12px">
                    <button class="btn btn-primary" onclick="generateResourcePlans('${escapeHtml(profile.id)}')" style="padding:4px 10px; font-size:11px; background:linear-gradient(135deg,#fbbf24,#f59e0b)">✨ 自动生成全案</button>
                    <button class="btn btn-secondary" onclick="sendAllResourcePlansToFastMix('${escapeHtml(profile.id)}')" style="padding:4px 10px; font-size:11px">📥 全部导入混剪</button>
                    <button class="btn btn-secondary" onclick="exportResourcePlansToExcel('${escapeHtml(profile.id)}')" style="padding:4px 10px; font-size:11px">📊 导出 Excel</button>
                </div>
            </div>
            <div id="resourcePlansList_${escapeHtml(profile.id)}" style="display:grid; gap:8px">
                <div style="color:var(--dim); font-size:12px; text-align:center; padding:12px">点击"自动生成全案"按钮，即可依据真实要素生成定制化视频脚本并移交矩阵。</div>
            </div>
        </div>
        <div style="display:flex; justify-content:space-between; align-items:center; gap:12px; padding:10px 14px; margin-top:8px; background:rgba(0,0,0,0.18); border:1px solid rgba(255,255,255,0.06); border-radius:10px; flex-wrap:wrap">
            <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap">
                <span style="font-size:11px; font-weight:600; color:var(--dim); margin-right:2px">本地素材:</span>
                <button class="btn btn-secondary" onclick="openLocalAssetFolder('${escapeHtml(profile.ylh_id)}')" style="padding:5px 12px; font-size:11px; display:inline-flex; align-items:center; gap:4px">📁 资产目录</button>
                <button class="btn btn-secondary" onclick="openResourceMediaGallery('${escapeHtml(profile.id)}')" style="padding:5px 12px; font-size:11px; display:inline-flex; align-items:center; gap:4px">🖼️ 查看素材</button>
                <button class="btn btn-secondary" onclick="uploadResourceSupplement('${escapeHtml(profile.id)}')" style="padding:5px 12px; font-size:11px; display:inline-flex; align-items:center; gap:4px">➕ 补充截图/视频</button>
            </div>
            <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap">
                <span style="font-size:11px; font-weight:600; color:var(--dim); margin-right:2px">多端协同:</span>
                ${profile.miniprogram_ref && profile.miniprogram_ref.customer_id
                    ? `<button class="btn btn-secondary" onclick="pullResourceFromMiniprogram('${escapeHtml(profile.miniprogram_ref.customer_id)}')" style="padding:5px 12px; font-size:11px; display:inline-flex; align-items:center; gap:4px">🔄 刷新小程序</button>`
                    : `<button class="btn btn-secondary" onclick="linkResourceToMiniprogram('${escapeHtml(profile.id)}')" style="padding:5px 12px; font-size:11px; display:inline-flex; align-items:center; gap:4px">🔗 关联小程序</button>`}
                <button class="btn btn-secondary" onclick="openMiniprogramPublishPreview('${escapeHtml(profile.id)}')" style="padding:5px 12px; font-size:11px; display:inline-flex; align-items:center; gap:4px; color:#10b981; border-color:rgba(16,185,129,0.3)">🚀 发布到小程序</button>
                ${profile.miniprogram_ref && profile.miniprogram_ref.customer_id
                    ? `<button class="btn btn-secondary" onclick="delistResourceFromMiniprogram('${escapeHtml(profile.id)}')" style="padding:5px 12px; font-size:11px; display:inline-flex; align-items:center; gap:4px; color:#f87171; border-color:rgba(248,113,113,0.3)">⏬ 下架</button>`
                    : ''}
                <button class="btn btn-primary" onclick="syncResourceProfile('${escapeHtml(profile.id)}')" style="padding:5px 12px; font-size:11px; display:inline-flex; align-items:center; gap:4px">☁️ 同步飞书</button>
            </div>
        </div>
    `);
    renderResourceCollectionProgress(profile);
    renderResourcePlansList(profile.id);
    updateMomentsModuleForProfile(profile);
    // 切换档案后刷新四类上传入口的"已入库"计数
    try { renderResourceUploadQueue(); } catch (_) {}
}

function inferFacilitySubtype(profile) {
    if (!profile) return '';
    const resourceFields = profile.resource_fields || {};
    const text = [
        profile.title,
        profile.intent,
        profile.raw_chat_text,
        profile.facility_subtype,
        profile['设施类型'],
        resourceFields['设施类型'],
        resourceFields['设施要求'],
        ...Object.keys(resourceFields),
        ...Object.values(resourceFields)
    ].join(' ');
    if (/冷库|冷藏|保鲜库|气调库|速冻|制冷|库容|冷链/.test(text)) return 'coldstorage';
    if (/圈舍|猪舍|鸡舍|鸭棚|牛棚|羊圈|养殖场|畜禽舍|棚舍|栏舍/.test(text)) return 'shed';
    if (/大棚|温室|连栋|单体棚|棚膜|阳光板|玻璃温室|骨架|跨度|肩高|顶高/.test(text)) return 'greenhouse';
    return '';
}

function getResourceCollectionFields(category, profile = null) {
    const specific = RESOURCE_CATEGORY_FIELDS[category] || [];
    if (category !== 'facility') {
        return [...RESOURCE_COMMON_FIELDS, ...specific];
    }
    const subtype = inferFacilitySubtype(profile);
    const filtered = subtype ? specific.filter(field => !field.facilitySubtype || field.facilitySubtype === subtype) : specific;
    return [...RESOURCE_COMMON_FIELDS, ...filtered];
}

function normalizeCollectedValue(value) {
    const text = String(value ?? '').trim();
    if (!text) return '';
    if (['-', '无', '暂无', '待核验', '待确认', '未知'].includes(text)) return '';
    if (text.includes('待核验客户')) return '';
    return text;
}

function getProfileFieldValue(profile, field) {
    if (!profile) return '';
    const direct = normalizeCollectedValue(profile[field.key]);
    if (direct) return direct;
    const resourceFields = profile.resource_fields || {};
    const candidates = [field.key, field.label, field.label.replace('/', ''), field.label.split('/')[0], ...(field.aliases || [])];
    for (const key of candidates) {
        const value = normalizeCollectedValue(resourceFields[key]);
        if (value) return value;
    }
    return '';
}

function applyResourceFieldValue(profile, key, value) {
    if (!profile) return;
    if (RESOURCE_PROFILE_FIELD_KEYS.has(key)) {
        profile[key] = value;
        return;
    }
    if (!profile.resource_fields || typeof profile.resource_fields !== 'object') {
        profile.resource_fields = {};
    }
    profile.resource_fields[key] = value;
}

function getResourceCollectionDraftProfile() {
    const current = getActiveResourceProfile();
    if (!current) return null;
    const draft = { ...current, resource_fields: { ...(current.resource_fields || {}) } };
    document.querySelectorAll('[data-resource-field-key]').forEach(input => {
        const key = decodeURIComponent(input.dataset.resourceFieldKey || '');
        let val = input.value.trim();
        const rawVal = (input.dataset.rawValue || '').trim();
        // 若当前输入框处于脱敏掩码状态（包含*且匹配掩码），从 data-raw-value 还原真实值，防止保存时破坏格式校验
        if (rawVal && (val.includes('*') || val === input.dataset.maskedValue)) {
            val = rawVal;
        }
        applyResourceFieldValue(draft, key, val);
    });
    return draft;
}

function getCollectedResourceItems(profile, category = '') {
    const targetCategory = category || (profile && profile.category) || '';
    const fields = getResourceCollectionFields(targetCategory, profile);
    return fields.map(field => ({ ...field, value: getProfileFieldValue(profile, field) }));
}

function getResourceFieldOptionHint(item, category = '') {
    const categoryHints = RESOURCE_CATEGORY_OPTION_HINTS[category] || {};
    return item.optionHint || categoryHints[item.key] || categoryHints[item.label] || RESOURCE_COMMON_OPTION_HINTS[item.key] || RESOURCE_COMMON_OPTION_HINTS[item.label] || '';
}

function getResourceCollectionStats(profile, category = '') {
    const items = getCollectedResourceItems(profile, category);
    const done = items.filter(item => item.value).length;
    const total = items.length;
    return {
        items,
        done,
        total,
        percent: total ? Math.round(done / total * 100) : 0
    };
}

function normalizeMissingFieldName(field) {
    let text = String(field || '').trim();
    if (!text) return '';
    if (/OCR待复核|timed out|timeout|operation timed out|识别失败/i.test(text)) return '';
    text = text
        .replace(/^仍需人工补充的关键字段[:：]?/, '')
        .replace(/^待补充[:：]?/, '')
        .replace(/^需确认[:：]?/, '')
        .replace(/^需要确认[:：]?/, '')
        .replace(/\s+/g, '')
        .replace(/[，。；;、]+$/g, '');
    return RESOURCE_MISSING_FIELD_ALIASES.get(text) || text;
}

function getDisplayMissingFields(profile) {
    if (!profile) return { items: [], total: 0 };
    const categorySelect = document.getElementById('resourceCategorySelect');
    const category = (categorySelect && categorySelect.value) || profile.category || '';
    const collectedItems = getCollectedResourceItems(profile, category);
    const collectedNames = new Set();
    const guideLabelByNormalizedName = new Map();

    // 1. 基础字段有值时，其所有同义词直接进入已收集集合
    const pPhone = String(profile.phone || '').trim();
    const pWechat = String(profile.wechat_id || '').trim();
    const pAddress = String(profile.address || '').trim();
    const pArea = String(profile.area || '').trim();
    const pPrice = String(profile.price || '').trim();

    if (pPhone && pPhone !== '-' && pPhone !== '—') {
        ['phone', '手机', '手机号', '客户手机号', '电话', '联系电话', '联系方式'].forEach(k => collectedNames.add(k));
    }
    if (pWechat && pWechat !== '-' && pWechat !== '—') {
        ['wechat', 'wechat_id', '微信', '微信号', '客户微信号'].forEach(k => collectedNames.add(k));
    }
    if (pAddress && pAddress !== '-' && pAddress !== '—') {
        ['address', '地址', '详细地址', '完整地址', '所在地区', '具体地址', '具体位置'].forEach(k => collectedNames.add(k));
    }
    if (pArea && pArea !== '-' && pArea !== '—') {
        ['area', '面积', '地块面积', '面积/规模', '需求面积', '规模'].forEach(k => collectedNames.add(k));
    }
    if (pPrice && pPrice !== '-' && pPrice !== '—') {
        ['price', '价格', '租金', '预算', '具体价格/预算', '预算范围', '报价'].forEach(k => collectedNames.add(k));
    }

    // 2. 扫描已收集表单项与 resource_fields
    const rf = profile.resource_fields || {};
    Object.keys(rf).forEach(k => {
        const val = String(rf[k] || '').trim();
        if (val && val !== '-' && val !== '—' && val !== '待确认') {
            collectedNames.add(k);
            collectedNames.add(normalizeMissingFieldName(k));
        }
    });

    collectedItems.forEach(item => {
        const names = [item.key, item.label, ...(item.aliases || [])].map(normalizeMissingFieldName).filter(Boolean);
        names.forEach(name => {
            guideLabelByNormalizedName.set(name, item.label);
            if (item.value && item.value !== '-' && item.value !== '—') {
                collectedNames.add(name);
                collectedNames.add(item.label);
                collectedNames.add(item.key);
            }
        });
    });

    const guideMissing = collectedItems
        .filter(item => !item.value || item.value === '-' || item.value === '—')
        .map(item => item.label);

    const modelMissing = (profile.missing_fields || [])
        .map(normalizeMissingFieldName)
        .filter(Boolean)
        .map(name => guideLabelByNormalizedName.get(name) || name);

    const deduped = [];
    const seen = new Set();
    [...guideMissing, ...modelMissing].forEach(name => {
        const normalized = normalizeMissingFieldName(name);
        if (!normalized || seen.has(normalized) || collectedNames.has(normalized) || collectedNames.has(name)) return;
        // 过滤代码级英文 key
        if (/^[a-zA-Z_]+$/.test(name) || /^[a-zA-Z_]+$/.test(normalized)) return;
        // 身份证免骚扰过滤
        if (/身份证|证件|id_card/i.test(name) || /身份证|证件|id_card/i.test(normalized)) return;
        seen.add(normalized);
        seen.add(name);
        deduped.push(name);
    });
    return { items: deduped.slice(0, 8), total: deduped.length };
}

function getFilteredModelMissingFields(profile) {
    if (!profile) return [];
    const categorySelect = document.getElementById('resourceCategorySelect');
    const category = (categorySelect && categorySelect.value) || profile.category || '';
    const collected = getCollectedResourceItems(profile, category).filter(item => item.value);
    const collectedNames = new Set();
    collected.forEach(item => {
        collectedNames.add(item.key);
        collectedNames.add(item.label);
        (item.aliases || []).forEach(alias => collectedNames.add(alias));
    });
    return (profile.missing_fields || []).filter(field => {
        const text = String(field || '').trim();
        if (!text) return false;
        for (const name of collectedNames) {
            if (name && (text === name || text.includes(name) || name.includes(text))) return false;
        }
        return true;
    });
}

function buildResourceDetailText(profile, collectedItems = null) {
    if (!profile) return '选择或解析档案后生成详情。';
    const detail = normalizeCollectedValue(profile.generated_detail);
    if (detail) return detail;
    return '尚未生成产业信息介绍。请点击“刷新生成”，系统会根据已收集字段调用大模型整理成书面化介绍。';
}

function updateResourceDetailText(profile, collectedItems = null) {
    const text = buildResourceDetailText(profile, collectedItems);
    ['resourceDetailText', 'resourceCurrentDetailText'].forEach(id => {
        const detailEl = document.getElementById(id);
        if (detailEl) detailEl.value = text;
    });
}

function markResourceCollectionDirty() {
    const saveBtn = document.getElementById('resourceSaveFieldsBtn');
    if (saveBtn) {
        saveBtn.disabled = false;
        saveBtn.textContent = '保存补充';
    }
    const draft = getResourceCollectionDraftProfile();
    if (!draft) return;
    const categorySelect = document.getElementById('resourceCategorySelect');
    const category = (categorySelect && categorySelect.value) || draft.category || '';
    const collected = getCollectedResourceItems(draft, category);
    const doneCount = collected.filter(item => item.value).length;
    const pct = collected.length ? Math.round(doneCount / collected.length * 100) : 0;
    const color = pct >= 80 ? '#4ade80' : (pct >= 50 ? '#fbbf24' : '#f87171');
    const typeEl = document.getElementById('resourceCollectionType');
    const percentEl = document.getElementById('resourceCollectionPercent');
    const barEl = document.getElementById('resourceCollectionBar');
    if (typeEl) typeEl.textContent = `${RESOURCE_CATEGORY_LABELS[category] || category} · 已收集 ${doneCount}/${collected.length}`;
    if (percentEl) {
        percentEl.textContent = `${pct}%`;
        percentEl.style.color = color;
    }
    if (barEl) {
        barEl.style.width = `${pct}%`;
        barEl.style.background = color;
    }
    updateResourceQuestionAndDetail(draft, collected);
}

function getFieldQuestionForMissingName(name, category = '') {
    const text = String(name || '').trim();
    if (!text) return '';
    const fields = getResourceCollectionFields(category);
    const found = fields.find(f => f.key === text || f.label === text || (f.aliases && f.aliases.includes(text)));
    if (found && found.question) return found.question;
    if (/身份证|证件|营业执照/i.test(text)) return '方便补充一下身份证正反面或营业执照照片吗？以便后续流转备案与实名核验。';
    if (/作物|农作物|腾退/i.test(text)) return '目前地上的农作物大概什么时候可以收割腾退完毕？';
    if (/交地|交付|进场/i.test(text)) return '这块地如果有合适老板定下来，最快哪天可以正式交地进场？';
    if (/免租/i.test(text)) return '承租老板进场翻耕整地，您这边是否方便给个15~30天的免租整理期？';
    if (/转让费|设施设备/i.test(text)) return '现场是否有设施设备需要收取转让费，还是按纯租金包干？';
    if (/权证|到期|年限|有效/i.test(text)) return '权证或承包协议的具体到期时间是哪年哪月？后续是否支持优先续签？';
    if (/土质|土壤|肥力/i.test(text)) return '现场土质大概属于什么类型（如沙壤土、水稻土），肥力情况如何？';
    if (/水|灌溉|排涝/i.test(text)) return '现场水源（河流水/地下水）与灌溉排涝条件方便介绍一下吗？';
    if (/电|三相电/i.test(text)) return '现场是否通三相动力电？接电是否方便？';
    if (/路|通行|交通/i.test(text)) return '大车、农用货车进出地头的道路通行条件如何？';
    return `方便向您了解一下【${text}】的具体情况吗？`;
}

function formatCustomerSalutation(rawName) {
    let name = String(rawName || '').trim();
    if (!name || ['未知', '待核验', '无', '暂无', '-', '待定'].includes(name) || name.includes('待核验')) {
        return '老板';
    }
    if (/^[\u4e00-\u9fa5]{1,3}总$/.test(name)) {
        return name;
    }
    name = name.replace(/(先生|女士|小姐|师傅|老板|经理|总)$/, '').trim();
    if (!name) return '老板';
    
    const compoundSurnames = ['欧阳', '诸葛', '司徒', '司马', '皇甫', '慕容', '上官', '西门', '东方', '独孤', '夏侯', '尉迟'];
    for (const comp of compoundSurnames) {
        if (name.startsWith(comp)) {
            return comp + '总';
        }
    }
    const firstChar = name.charAt(0);
    if (/[\u4e00-\u9fa5]/.test(firstChar)) {
        return firstChar + '总';
    }
    return '老板';
}

function updateResourceQuestionAndDetail(profile, collected) {
    const scriptEl = document.getElementById('resourceQuestionScript');
    const categorySelect = document.getElementById('resourceCategorySelect');
    const category = (categorySelect && categorySelect.value) || (profile && profile.category) || '';
    
    // 动态根据当前档案/草稿获取最新的待补字段（严格排除身份证件，严禁过度催要）
    const displayMissing = getDisplayMissingFields(profile);
    const missingNames = (displayMissing.items || []).filter(name => !/身份证|证件|idcard/i.test(name));
    
    // 实时动态同步刷新右侧面板的待补字段 Pills 徽章
    const pillsEl = document.getElementById('resourceMissingPills');
    if (pillsEl) {
        safeSetHTML(pillsEl, missingNames.map(x => `<span style="display:inline-block; margin:2px; padding:2px 7px; border-radius:999px; background:rgba(251,191,36,0.12); color:#fbbf24">${escapeHtml(x)}</span>`).join('') || '<span style="color:#4ade80">已收集字段不会再显示为待补</span>');
    }
    const pillsHintEl = document.getElementById('resourceMissingPillsHint');
    if (pillsHintEl) {
        const hiddenCount = Math.max(0, displayMissing.total - missingNames.length);
        pillsHintEl.textContent = `已收集字段会自动过滤；同义字段已合并。${hiddenCount ? `另有 ${hiddenCount} 个低优先级字段在左侧收集清单中继续补充。` : ''}`;
    }

    if (scriptEl) {
        // 尊称优化：绝不直呼全名，姓氏加总（如陈总、林总），无姓名则称呼老板
        const salutation = formatCustomerSalutation(profile && profile.customer_name);
        if (!missingNames.length) {
            scriptEl.value = `${salutation}您好，这块资源的各项核心信息已全量收集齐全并完成核验，我们已为您生成专属宣发全案和小程序卡片，后续有客户预约看地我会第一时间同步给您！`;
        } else {
            const topQuestions = missingNames.slice(0, 4);
            const questions = topQuestions.map((fieldName, index) => `${index + 1}. ${getFieldQuestionForMissingName(fieldName, category)}`).join('\n');
            scriptEl.value = `${salutation}您好！为了更好地帮您对接承租客户与视频推广，我这边还需要向您了解几个关键信息，麻烦您方便时补充一下：\n${questions}`;
        }
    }
    updateResourceDetailText(profile, collected);
}

function getActiveResourceProfile() {
    if (window.__resourcePrivateCache && resourceCurrentProfileId && window.__resourcePrivateCache[resourceCurrentProfileId]) {
        return window.__resourcePrivateCache[resourceCurrentProfileId];
    }
    return resourceProfiles.find(p => p.id === resourceCurrentProfileId) || null;
}

function toggleResourceFieldMask(fieldDomId) {
    const input = document.getElementById(fieldDomId);
    const btn = document.getElementById(fieldDomId + '_toggle');
    if (!input || !btn) return;
    const isMasked = input.dataset.isMasked === 'true';
    if (isMasked) {
        input.value = input.dataset.rawValue || '';
        input.dataset.isMasked = 'false';
        btn.textContent = '🙈 脱敏';
    } else {
        input.value = input.dataset.maskedValue || '';
        input.dataset.isMasked = 'true';
        btn.textContent = '👁️ 查看明文';
    }
}

function onResourceFieldInput(input) {
    markResourceCollectionDirty();
    if (!input) return;
    const val = input.value.trim();
    if (!val.includes('*')) {
        input.dataset.rawValue = val;
        const key = decodeURIComponent(input.dataset.resourceFieldKey || '');
        if (key.includes('id_card') || key.includes('身份证')) {
            input.dataset.maskedValue = maskResourceIdCard(val);
        } else if (key.includes('phone') || key.includes('电话')) {
            input.dataset.maskedValue = maskResourcePhone(val);
        }
    }
}

function renderResourceCollectionProgress(profile = null) {
    const current = profile || getActiveResourceProfile();
    const categorySelect = document.getElementById('resourceCategorySelect');
    const category = (categorySelect && categorySelect.value) || (current && current.category) || '';
    const typeEl = document.getElementById('resourceCollectionType');
    const percentEl = document.getElementById('resourceCollectionPercent');
    const barEl = document.getElementById('resourceCollectionBar');
    const fieldsEl = document.getElementById('resourceCollectionFields');
    const scriptEl = document.getElementById('resourceQuestionScript');
    const detailEl = document.getElementById('resourceDetailText');
    const saveBtn = document.getElementById('resourceSaveFieldsBtn');
    if (!typeEl || !percentEl || !barEl || !fieldsEl) return;

    if (!category) {
        typeEl.textContent = '先选择建档类型';
        percentEl.textContent = '0%';
        percentEl.style.color = '#fbbf24';
        barEl.style.width = '0%';
        barEl.style.background = '#fbbf24';
        safeSetHTML(fieldsEl, `<div style="grid-column:1/-1; color:var(--dim); text-align:center; padding:18px">请选择建档类型后展示字段清单</div>`);
        if (scriptEl) scriptEl.value = '请选择建档类型后生成话术。';
        if (detailEl) detailEl.value = '选择或解析档案后生成详情。';
        if (saveBtn) saveBtn.disabled = true;
        return;
    }

    const stats = getResourceCollectionStats(current, category);
    const collected = stats.items;
    const doneCount = stats.done;
    const pct = stats.percent;
    const color = pct >= 80 ? '#4ade80' : (pct >= 50 ? '#fbbf24' : '#f87171');

    typeEl.textContent = `${RESOURCE_CATEGORY_LABELS[category] || category} · 已收集 ${doneCount}/${stats.total}`;
    percentEl.textContent = `${pct}%`;
    percentEl.style.color = color;
    barEl.style.width = `${pct}%`;
    barEl.style.background = color;
    const essentialKeys = new Set(['customer_name', 'phone', 'title', '产业类型', 'area', 'address', 'price', 'transaction_method', '需求主题', '需求资源类型', '期望区域', '需求面积', '预算范围']);
    const renderField = (item) => {
        const ok = Boolean(item.value);
        const bg = ok ? 'rgba(74,222,128,0.08)' : 'rgba(248,113,113,0.08)';
        const border = ok ? 'rgba(74,222,128,0.35)' : 'rgba(248,113,113,0.35)';
        const labelColor = ok ? '#86efac' : '#fca5a5';
        const isSensitive = item.key === 'phone' || item.key === 'id_card' || item.key === '联系电话' || item.key === '身份证号';
        const rawValue = String(item.value || '').trim();
        const maskedValue = isSensitive ? (item.key.includes('id_card') || item.key.includes('身份证') ? maskResourceIdCard(rawValue) : maskResourcePhone(rawValue)) : rawValue;
        const displayValue = isSensitive && rawValue ? maskedValue : rawValue;
        const optionHint = getResourceFieldOptionHint(item, category);
        const hintHtml = optionHint ? `<span title="${escapeHtml(optionHint)}" style="font-size:10px; font-weight:500; color:#94a3b8; margin-left:4px">（${escapeHtml(optionHint)}）</span>` : '';
        const fieldDomId = 'field_input_' + encodeURIComponent(item.key).replace(/%/g, '_');
        const eyeBtn = isSensitive && rawValue ? `
            <button type="button" onclick="toggleResourceFieldMask('${fieldDomId}')" id="${fieldDomId}_toggle" style="background:rgba(56,189,248,0.12); border:1px solid rgba(56,189,248,0.3); border-radius:4px; color:#38bdf8; font-size:10px; padding:2px 6px; cursor:pointer" title="点击切换明文/脱敏">👁️ 查看明文</button>
        ` : '';
        return `
            <div style="border:1px solid ${border}; background:${bg}; border-radius:8px; padding:8px; min-height:58px">
                <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:4px">
                    <div style="font-size:12px; font-weight:700; color:${labelColor}; line-height:1.35">${escapeHtml(item.label)}${hintHtml}</div>
                    ${eyeBtn}
                </div>
                <textarea id="${fieldDomId}" data-resource-field-key="${encodeURIComponent(item.key)}" data-raw-value="${escapeHtml(rawValue)}" data-masked-value="${escapeHtml(maskedValue)}" data-is-masked="${isSensitive && rawValue ? 'true' : 'false'}" oninput="onResourceFieldInput(this)" placeholder="待收集，可手动补充" style="width:100%; min-height:40px; background:rgba(0,0,0,0.22); border:1px solid ${border}; border-radius:6px; color:${ok ? 'var(--text)' : '#fca5a5'}; padding:6px; font-size:12px; line-height:1.4; resize:vertical">${escapeHtml(displayValue)}</textarea>
            </div>
        `;
    };

    const essentialItems = [];
    const advancedItems = [];
    collected.forEach((item, index) => {
        if (essentialKeys.has(item.key) || index < 8) {
            essentialItems.push(item);
        } else {
            advancedItems.push(item);
        }
    });

    let html = essentialItems.map(renderField).join('');
    
    if (advancedItems.length > 0) {
        html += `
            <div style="grid-column: 1 / -1; margin-top: 10px;">
                <details>
                    <summary style="cursor: pointer; color: var(--accent); font-weight: 700; padding: 8px; background: rgba(255,255,255,0.05); border-radius: 6px;">📂 展开/折叠其余 ${advancedItems.length} 个非必填字段</summary>
                    <div style="display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; margin-top: 10px;">
                        ${advancedItems.map(renderField).join('')}
                    </div>
                </details>
            </div>
        `;
    }
    safeSetHTML(fieldsEl, html);

    if (saveBtn) saveBtn.disabled = !current;
    updateResourceQuestionAndDetail(current, collected);
}

function copyResourceQuestionScript() {
    const script = document.getElementById('resourceQuestionScript');
    if (!script || !script.value.trim()) {
        showToast('暂无可复制话术', 'error');
        return;
    }
    copyText(script.value);
}

function copyResourceDetailText(sourceId = 'resourceDetailText') {
    const detail = document.getElementById(sourceId) || document.getElementById('resourceDetailText');
    if (!detail || !detail.value.trim() || detail.value.includes('选择或解析档案后')) {
        showToast('暂无可复制详情', 'error');
        return;
    }
    copyText(detail.value);
}

async function generateResourceDetailText(profileId) {
    const profile = resourceProfiles.find(p => p.id === profileId);
    if (!profile) {
        showToast('未找到客户档案', 'error');
        return;
    }
    const draft = getResourceCollectionDraftProfile() || profile;
    const categorySelect = document.getElementById('resourceCategorySelect');
    const category = (categorySelect && categorySelect.value) || draft.category || profile.category;
    const collectedFields = getCollectedResourceItems({ ...draft, category }, category)
        .filter(item => item.value)
        .map(item => ({ key: item.key, label: item.label, value: item.value }));
    const detailEl = document.getElementById('resourceCurrentDetailText');
    if (detailEl) detailEl.value = '正在调用大模型生成产业信息介绍...';
    try {
        const res = await api('resource_generate_detail', { id: profileId, collected_fields: collectedFields });
        if (!res.success) {
            showToast(res.error || '生成失败', 'error');
            if (detailEl) detailEl.value = buildResourceDetailText(profile);
            return;
        }
        const idx = resourceProfiles.findIndex(p => p.id === profileId);
        if (idx >= 0) resourceProfiles[idx] = res.profile;
        renderResourceProfiles();
        renderResourceCurrentProfile(res.profile);
        showToast('产业信息介绍已重新生成', 'success');
    } catch (e) {
        showToast(`生成失败: ${e.message}`, 'error');
        if (detailEl) detailEl.value = buildResourceDetailText(profile);
    }
}

async function saveResourceCollectionFields() {
    const current = getActiveResourceProfile();
    const draft = getResourceCollectionDraftProfile();
    if (!current || !draft) {
        showToast('请先选择一个客户档案', 'error');
        return;
    }
    const categorySelect = document.getElementById('resourceCategorySelect');
    const category = (categorySelect && categorySelect.value) || draft.category || current.category;
    const cleanedResourceFields = {};
    Object.entries(draft.resource_fields || {}).forEach(([key, value]) => {
        const text = String(value ?? '').trim();
        if (text) cleanedResourceFields[key] = text;
    });
    const updates = {
        category,
        resource_fields: cleanedResourceFields,
        missing_fields: getDisplayMissingFields({ ...draft, category, resource_fields: cleanedResourceFields }).items
    };
    RESOURCE_PROFILE_FIELD_KEYS.forEach(key => {
        updates[key] = String(draft[key] ?? '').trim();
    });

    // 格式强校验：手机号 (如果填写，必须是 11 位有效手机号)
    if (updates.phone && !/^1[3-9]\d{9}$/.test(updates.phone)) {
        showToast('保存失败：联系电话必须是11位有效手机号', 'error');
        const phoneInput = document.querySelector('textarea[data-resource-field-key="phone"]');
        if (phoneInput) {
            phoneInput.style.border = '2px solid var(--danger)';
            phoneInput.focus();
        }
        return;
    } else {
        const phoneInput = document.querySelector('textarea[data-resource-field-key="phone"]');
        if (phoneInput) phoneInput.style.border = '';
    }

    // 格式强校验：身份证号 (如果填写，必须是 18 位身份证字符)
    if (updates.id_card && !/^\d{17}[\dXx]$/.test(updates.id_card)) {
        showToast('保存失败：身份证号必须是18位有效字符', 'error');
        const idCardInput = document.querySelector('textarea[data-resource-field-key="id_card"]');
        if (idCardInput) {
            idCardInput.style.border = '2px solid var(--danger)';
            idCardInput.focus();
        }
        return;
    } else {
        const idCardInput = document.querySelector('textarea[data-resource-field-key="id_card"]');
        if (idCardInput) idCardInput.style.border = '';
    }

    const saveBtn = document.getElementById('resourceSaveFieldsBtn');
    if (saveBtn) {
        saveBtn.disabled = true;
        saveBtn.textContent = '保存中...';
    }
    try {
        const res = await api('resource_update_profile', { id: current.id, updates });
        if (!res.success) {
            showToast(res.error || '保存失败', 'error');
            return;
        }
        const idx = resourceProfiles.findIndex(p => p.id === current.id);
        if (idx >= 0) {
            window.__resourcePrivateCache = window.__resourcePrivateCache || {};
            window.__resourcePrivateCache[current.id] = res.profile;
            // 列表全局 DTO 严格保存脱敏版本，严禁明文污染
            resourceProfiles[idx] = {
                ...res.profile,
                phone: maskResourcePhone(res.profile.phone),
                id_card: maskResourceIdCard(res.profile.id_card),
                wechat_id: maskResourceWechat(res.profile.wechat_id)
            };
        }
        renderResourceProfiles();
        renderResourceCurrentProfile(res.profile);
        showToast('补充信息已保存', 'success');

        // 若勾选"同步小程序"，且该档案已关联小程序，则自动 push
        const autoPush = document.getElementById('resourceAutoPushMp');
        const hasMpRef = res.profile && res.profile.miniprogram_ref && res.profile.miniprogram_ref.customer_id;
        if (autoPush && autoPush.checked && hasMpRef) {
            try {
                const pushRes = await api('resource_push_to_miniprogram', { id: current.id, force_create: false });
                if (pushRes && pushRes.success) {
                    showToast('已同步到小程序', 'success');
                } else if (pushRes && pushRes.error) {
                    showToast(`小程序同步提示: ${pushRes.error}`, 'warning');
                }
            } catch (pushErr) {
                console.warn('自动同步小程序失败：', pushErr);
            }
        }
    } catch (e) {
        showToast(`保存失败: ${e.message}`, 'error');
    } finally {
        if (saveBtn) {
            saveBtn.disabled = false;
            saveBtn.textContent = '保存补充';
        }
    }
}

function resourceMiniField(label, value, icon = '📌', span = 1, isSensitive = false, fieldKey = '') {
    const valText = String(value || '').trim();
    const hasVal = valText && valText !== '-' && valText !== '—';
    if (!isSensitive) {
        return `
            <div style="grid-column:span ${span}; background:linear-gradient(145deg, rgba(255,255,255,0.04), rgba(255,255,255,0.015)); border:1px solid rgba(255,255,255,0.08); border-radius:10px; padding:10px 12px; display:flex; flex-direction:column; justify-content:space-between; min-width:0; transition:border-color 0.2s" onmouseover="this.style.borderColor='rgba(56,189,248,0.4)'" onmouseout="this.style.borderColor='rgba(255,255,255,0.08)'">
                <div style="display:flex; align-items:center; gap:5px; font-size:11px; color:#94a3b8; margin-bottom:5px">
                    <span style="font-size:12px">${icon}</span>
                    <span>${label}</span>
                </div>
                <div style="font-size:13px; font-weight:${hasVal ? '700' : '400'}; color:${hasVal ? '#f8fafc' : '#64748b'}; word-break:break-all; line-height:1.4">
                    ${hasVal ? escapeHtml(valText) : '待补充'}
                </div>
            </div>
        `;
    }
    const maskedText = fieldKey === 'id_card' ? maskResourceIdCard(valText) : (fieldKey === 'wechat_id' ? maskResourceWechat(valText) : maskResourcePhone(valText));
    const uniqueId = 'mini_field_' + Math.random().toString(36).slice(2, 9);
    return `
        <div style="grid-column:span ${span}; background:linear-gradient(145deg, rgba(255,255,255,0.04), rgba(255,255,255,0.015)); border:1px solid rgba(255,255,255,0.08); border-radius:10px; padding:10px 12px; display:flex; flex-direction:column; justify-content:space-between; min-width:0; transition:border-color 0.2s" onmouseover="this.style.borderColor='rgba(56,189,248,0.4)'" onmouseout="this.style.borderColor='rgba(255,255,255,0.08)'">
            <div style="display:flex; align-items:center; justify-content:space-between; gap:5px; font-size:11px; color:#94a3b8; margin-bottom:5px">
                <div style="display:flex; align-items:center; gap:5px">
                    <span style="font-size:12px">${icon}</span>
                    <span>${label}</span>
                </div>
                ${hasVal ? `<button type="button" onclick="toggleMiniFieldMask('${uniqueId}')" style="background:transparent; border:none; color:#38bdf8; cursor:pointer; font-size:11px; padding:0; display:inline-flex; align-items:center" title="切换明文/脱敏" id="${uniqueId}_btn">👁️</button>` : ''}
            </div>
            <div id="${uniqueId}" data-raw-val="${escapeHtml(valText)}" data-masked-val="${escapeHtml(maskedText)}" data-is-masked="true" style="font-size:13px; font-weight:${hasVal ? '700' : '400'}; color:${hasVal ? '#f8fafc' : '#64748b'}; word-break:break-all; line-height:1.4; font-family:monospace">
                ${hasVal ? escapeHtml(maskedText) : '待补充'}
            </div>
        </div>
    `;
}

function toggleMiniFieldMask(elemId) {
    const el = document.getElementById(elemId);
    const btn = document.getElementById(elemId + '_btn');
    if (!el || !btn) return;
    const isMasked = el.dataset.isMasked === 'true';
    if (isMasked) {
        el.textContent = el.dataset.rawVal;
        el.dataset.isMasked = 'false';
        btn.textContent = '🙈';
    } else {
        el.textContent = el.dataset.maskedVal;
        el.dataset.isMasked = 'true';
        btn.textContent = '👁️';
    }
}

async function uploadResourceScreenshot() {
    const btn = document.getElementById('resourceUploadBtn');
    const status = document.getElementById('resourceUploadStatus');
    const categorySelect = document.getElementById('resourceCategorySelect');
    const queue = Array.isArray(window.__resourceUploadQueue) ? window.__resourceUploadQueue : [];
    if (!queue.length) {
        showToast('请先在四个入口里选择要上传的文件', 'error');
        return;
    }
    // 允许建档类型留空：如果只上传了聊天记录截图，未手动选择类型，则前端自动默认按「需求信息 (demand)」或大模型自动识别建档
    let categoryValue = categorySelect ? categorySelect.value : '';
    if (!categoryValue) {
        const onlyChat = queue.every(item => item.category === 'sensitive_chat');
        if (onlyChat) {
            categoryValue = 'demand';
            if (categorySelect) categorySelect.value = 'demand';
        }
    }

    // 分类信息按队列顺序生成（后端按顺序 pop，与 files 顺序一一对应）
    const fileClassifications = queue.map(item => ({
        fileName: item.file.name,
        category: item.category
    }));

    const form = new FormData();
    form.append('_token', getStudioWriteToken?.() || '');
    queue.forEach(item => form.append('files', item.file));
    form.append('notes', (document.getElementById('resourceOperatorNotes') || {}).value || '');
    form.append('category', categoryValue || '');
    form.append('fileClassifications', JSON.stringify(fileClassifications));
    if (btn) btn.disabled = true;
    if (status) {
        status.className = 'status info';
        safeSetHTML(status, `解析中 0/${queue.length}`);
    }
    try {
        const res = await fetch('/api/resource/upload_screenshot', {
            method: 'POST',
            headers: { 'X-Agri-Studio-Token': getStudioWriteToken?.() || '' },
            body: form
        });
        const data = await res.json();
        if (!res.ok || !data.success) throw new Error(data.error || `HTTP ${res.status}`);
        if (status) {
            status.className = 'status success';
            safeSetHTML(status, `已合并建档`);
        }
        const successCount = data.profiles ? data.profiles.length : 1;
        const errorCount = data.errors ? data.errors.length : 0;
        showToast(`已合并为 ${successCount} 个客户档案，失败素材 ${errorCount} 个`, 'success');
        // 上传成功后清空四路上传队列
        window.__resourceUploadQueue = [];
        renderResourceUploadQueue();
        await refreshResourceProfiles();
        renderResourceCurrentProfile(data.profile || (data.profiles && data.profiles[0]));
    } catch (e) {
        if (status) {
            status.className = 'status error';
            safeSetHTML(status, '失败');
        }
        showToast(`上传解析失败: ${e.message}`, 'error');
    } finally {
        if (btn) btn.disabled = false;
    }
}

async function refreshResourceProfiles() {
    const tbody = document.getElementById('resourceProfilesTableBody');
    safeSetHTML(tbody, `<tr><td colspan="10" style="padding:24px; color:var(--dim); text-align:center">正在加载...</td></tr>`);
    try {
        const res = await api('resource_profiles');
        if (res.success) {
            resourceProfiles = res.profiles || [];
            window._resourceProfiles = resourceProfiles;
            window._resourceGrowthByYlh = {};
            try {
                const growth = await api('resource_growth_summary');
                const items = growth && growth.success && Array.isArray(growth.items) ? growth.items : [];
                items.forEach(item => {
                    if (item && item.ylh_id) window._resourceGrowthByYlh[item.ylh_id] = item;
                });
            } catch (_) {}
            renderResourceProfiles();
            
            const lastId = localStorage.getItem('agri_last_resource_profile_id');
            const lastProfile = lastId ? resourceProfiles.find(p => p.id === lastId) : null;
            
            if (lastProfile) {
                // 默认加载上次浏览的档案，避免每次刷新要重选
                await renderResourceCurrentProfileById(lastId);
            } else if (!resourceCurrentProfileId && resourceProfiles[0]) {
                renderResourceCurrentProfile(null);
            }
        }
    } catch (e) {
        safeSetHTML(tbody, `<tr><td colspan="10" style="padding:24px; color:var(--danger); text-align:center">读取失败：${escapeHtml(e.message)}</td></tr>`);
    }
}

function renderResourceProfiles() {
    const tbody = document.getElementById('resourceProfilesTableBody');
    if (!tbody) return;
    const q = ((document.getElementById('resourceSearchInput') || {}).value || '').trim().toLowerCase();
    const rows = resourceProfiles.filter(p => {
        if (!q) return true;
        return [p.ylh_id, p.customer_name, p.phone, p.wechat_id, p.title, p.intent, p.address].join(' ').toLowerCase().includes(q);
    });

    // 动态同步更新台账计数徽章与待同步按钮状态
    const badge = document.getElementById('resourceTableCountBadge');
    if (badge) {
        if (q) {
            badge.textContent = `筛选 ${rows.length}/${resourceProfiles.length} 档`;
            badge.style.background = 'rgba(59,130,246,0.12)';
            badge.style.color = '#93c5fd';
            badge.style.borderColor = 'rgba(59,130,246,0.25)';
        } else {
            badge.textContent = `共 ${resourceProfiles.length} 档`;
            badge.style.background = 'rgba(74,222,128,0.12)';
            badge.style.color = '#86efac';
            badge.style.borderColor = 'rgba(74,222,128,0.25)';
        }
    }
    const syncBtn = document.getElementById('resourceSyncPendingBtn');
    if (syncBtn) {
        const pendingCount = resourceProfiles.filter(p => !(p.feishu_status || '').includes('已同步')).length;
        if (pendingCount > 0) {
            syncBtn.innerHTML = `<span>☁️</span> 同步待处理 <span style="background:rgba(255,255,255,0.25); font-size:10px; padding:1px 6px; border-radius:10px; font-weight:600">${pendingCount}</span>`;
            syncBtn.title = `将 ${pendingCount} 份待同步档案批量同步至飞书多维表格`;
        } else {
            syncBtn.innerHTML = `<span>☁️</span> 同步待处理`;
            syncBtn.title = `所有档案已完成飞书同步`;
        }
    }

    if (!rows.length) {
        safeSetHTML(tbody, `<tr><td colspan="10" style="padding:24px; color:var(--dim); text-align:center">暂无客户档案</td></tr>`);
        return;
    }
    safeSetHTML(tbody, rows.map(p => {
        const stats = getResourceCollectionStats(p, p.category)
        const sourceBadge = renderResourceSourceBadge(p)
        const isHotAsset = (p.growth_status === 'boost' || (p.growth_score && p.growth_score >= 80))
        const reviewRating = (p.resource_fields && p.resource_fields['最新复盘评级']) || ''
        const growth = (window._resourceGrowthByYlh || {})[p.ylh_id] || {}
        const flywheelStage = growth.flywheel_stage || ''
        const flywheelNext = growth.next_flywheel_action || ''
        return `
        <tr style="border-bottom:1px solid rgba(255,255,255,0.04)">
            <td style="padding:9px 8px; font-family:monospace; color:#86efac">
                <div>${escapeHtml(p.ylh_id)}</div>
                ${isHotAsset ? '<div style="display:inline-block; margin-top:2px; font-size:10px; background:rgba(239,68,68,0.2); color:#f87171; border:1px solid rgba(239,68,68,0.4); border-radius:4px; padding:1px 4px; font-weight:600">🔥 爆款高热</div>' : ''}
                ${reviewRating ? `<div style="font-size:10px; color:#fbbf24; margin-top:2px; max-width:140px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap" title="${escapeHtml(reviewRating)}">${escapeHtml(reviewRating)}</div>` : ''}
            </td>
            <td style="padding:9px 8px; font-weight:700">${escapeHtml(p.customer_name)}</td>
            <td style="padding:9px 8px; font-family:monospace">
                <div>${escapeHtml(maskResourcePhone(p.phone))}</div>
                <div style="color:var(--dim); margin-top:3px">微信：${escapeHtml(maskResourceWechat(p.wechat_id))}</div>
            </td>
            <td style="padding:9px 8px">${escapeHtml(p.category_label)}</td>
            <td style="padding:9px 8px; max-width:300px">
                <div style="font-weight:700; color:#e2e8f0">${escapeHtml(p.title)}</div>
                <div style="color:var(--dim); overflow:hidden; text-overflow:ellipsis; white-space:nowrap">${escapeHtml(p.intent || '')}</div>
                ${flywheelStage ? `<div style="margin-top:4px; font-size:11px; color:#86efac">${escapeHtml(flywheelStage)}</div>` : ''}
                ${flywheelNext ? `<div style="font-size:11px; color:#93c5fd; max-width:280px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap" title="${escapeHtml(flywheelNext)}">${escapeHtml(flywheelNext)}</div>` : ''}
            </td>
            <td style="padding:9px 8px; max-width:220px; color:var(--dim); overflow:hidden; text-overflow:ellipsis; white-space:nowrap">${escapeHtml(p.address || '-')}</td>
            <td style="padding:9px 8px">${resourceCompletenessBar(stats.percent, `${stats.done}/${stats.total}`)}</td>
            <td style="padding:9px 8px">${resourceStatusBadge(p.feishu_status)}</td>
            <td style="padding:9px 8px">${sourceBadge}</td>
            <td style="padding:8px 8px; width:200px; min-width:200px; vertical-align:middle">
                <div style="display:flex; flex-direction:column; gap:5px; width:100%">
                    <!-- 主操作网格：2行2列等宽对称对齐 -->
                    <div style="display:grid; grid-template-columns: 1fr 1fr; gap:5px; width:100%">
                        <button onclick="renderResourceCurrentProfileById('${escapeHtml(p.id)}')"
                                class="btn btn-secondary"
                                style="padding:5px 0; font-size:11px; font-weight:500; display:flex; align-items:center; justify-content:center; gap:3px"
                                title="查看并维护该档案完整要素">
                            <span>👁️</span> 详情
                        </button>
                        <button onclick="syncResourceProfile('${escapeHtml(p.id)}')"
                                class="btn btn-primary"
                                style="padding:5px 0; font-size:11px; font-weight:500; display:flex; align-items:center; justify-content:center; gap:3px"
                                title="同步至飞书多维表格">
                            <span>☁️</span> 同步飞书
                        </button>
                        <button onclick="sendResourceToMatrixPublish('${escapeHtml(p.ylh_id)}')"
                                class="btn btn-secondary"
                                style="padding:5px 0; font-size:11px; font-weight:500; display:flex; align-items:center; justify-content:center; gap:3px; color:#15803d; border-color:rgba(21,128,61,0.25); background:rgba(21,128,61,0.04)"
                                title="移交该资产到矩阵快剪流水线">
                            <span>🎬</span> 生成发布
                        </button>
                        <button onclick="feedResourceToCreatorTopic('${escapeHtml(p.ylh_id)}')"
                                class="btn btn-secondary"
                                style="padding:5px 0; font-size:11px; font-weight:500; display:flex; align-items:center; justify-content:center; gap:3px; color:#b45309; border-color:rgba(180,83,9,0.25); background:rgba(180,83,9,0.04)"
                                title="在短视频运营助手为该资产一键裂变选题">
                            <span>💡</span> 裂变选题
                        </button>
                    </div>
                    <!-- 朋友圈九宫格发圈全案入口 -->
                    <button onclick="openResourceMomentsModal('${escapeHtml(p.id)}')"
                            class="btn btn-secondary"
                            style="padding:4px 0; font-size:11px; font-weight:600; display:flex; align-items:center; justify-content:center; gap:4px; color:#10b981; border-color:rgba(16,185,129,0.35); background:rgba(16,185,129,0.08); width:100%"
                            title="一键制作该资产微信朋友圈 9 宫格高清图集与配套文案">
                        <span>📱</span> 朋友圈九宫格
                    </button>
                    <!-- 次级操作行：小程序联动与删除 -->
                    <div style="display:flex; justify-content:${p.miniprogram_ref && p.miniprogram_ref.customer_id ? 'space-between' : 'flex-end'}; align-items:center; padding:1px 2px 0">
                        ${p.miniprogram_ref && p.miniprogram_ref.customer_id
                            ? `<button onclick="pullResourceFromMiniprogram('${escapeHtml(p.miniprogram_ref.customer_id)}')"
                                       class="btn btn-secondary"
                                       style="padding:2px 6px; font-size:10px; height:20px; line-height:1; color:var(--dim)"
                                       title="从小程序刷新此档案">🔄 拉小程序</button>`
                            : ''}
                        <button onclick="deleteResourceProfile('${escapeHtml(p.id)}')"
                                style="background:none; border:none; color:#dc2626; font-size:11px; cursor:pointer; padding:2px 6px; border-radius:4px; display:inline-flex; align-items:center; gap:2px; opacity:0.8; transition:all 0.15s"
                                onmouseover="this.style.opacity='1'; this.style.background='rgba(239,68,68,0.1)'"
                                onmouseout="this.style.opacity='0.8'; this.style.background='none'"
                                title="删除该档案">
                            <span>🗑️</span> 删除
                        </button>
                    </div>
                </div>
            </td>
        </tr>
    `
    }).join(''));
}

// —— 渲染档案来源徽标：区分微信小程序 / 微信截图批处理 / 手工建档 ——
function renderResourceSourceBadge(profile) {
    if (!profile) return '<span style="color:var(--dim); font-size:11px">-</span>';
    const source = profile.source_channel || profile.source || '';
    const hasMpRef = profile.miniprogram_ref && profile.miniprogram_ref.customer_id;
    let label = '手工建档';
    let color = '#94a3b8';
    if (hasMpRef || source === 'wechat_miniprogram' || source === 'wechat_miniprogram_linked') {
        label = '📱 小程序';
        color = '#10b981';
    } else if (source === 'wechat_media_batch') {
        label = '📷 截图批处理';
        color = '#60a5fa';
    } else if (source === 'wechat_screenshot') {
        label = '📷 截图';
        color = '#60a5fa';
    } else if (source === 'wechat_video') {
        label = '🎥 视频';
        color = '#60a5fa';
    }
    const tip = hasMpRef ? `小程序ID: ${profile.miniprogram_ref.customer_id}` : source;
    return `<span title="${escapeHtml(tip)}" style="display:inline-block; padding:2px 8px; border-radius:999px; border:1px solid ${color}; color:${color}; font-size:11px; white-space:nowrap">${label}</span>`;
}

async function renderResourceCurrentProfileById(id) {
    let profile = resourceProfiles.find(p => p.id === id);
    if (!profile) {
        showToast('未找到档案', 'error');
        return;
    }
    try {
        // 🔥 P0 修复(2026-07-15): 列表只拿脱敏 DTO，点击详情后凭写令牌单条解锁。
        const res = await api('resource_profile_private', { id });
        if (!res.success || !res.profile) {
            showToast(res.error || '敏感详情读取失败', 'error');
            return;
        }
        profile = res.profile;
        window.__resourcePrivateCache = window.__resourcePrivateCache || {};
        window.__resourcePrivateCache[id] = profile;
        // 注意：单条解锁只保存在私有缓存用于编辑与详情，严禁回写污染列表视图的 resourceProfiles 数组
    } catch (e) {
        showToast(`敏感详情读取失败：${e.message}`, 'error');
        return;
    }
    const categorySelect = document.getElementById('resourceCategorySelect');
    if (categorySelect && profile.category) {
        categorySelect.value = profile.category;
    }
    renderResourceCurrentProfile(profile);
    const el = document.getElementById('resourceCurrentProfile');
    if (el) el.scrollIntoView({ behavior: 'smooth', block: 'center' });
    showToast(`已打开档案：${profile.ylh_id || profile.customer_name}`, 'success');
}

async function loadResourceBitableTables() {
    const status = document.getElementById('resourceBitableStatus');
    const select = document.getElementById('resourceTableSelect');
    try {
        const res = await api('resource_bitable_tables');
        if (res.success && select) {
            const tables = res.tables || [];
            safeSetHTML(select, `<option value="">按建档类型自动匹配</option>` + tables.map(t => `<option value="${escapeHtml(t.table_id)}">${escapeHtml(t.name || t.table_id)}</option>`).join(''));
            if (status) {
                safeSetHTML(status, tables.length
                    ? `✅ 已读取 ${tables.length} 个数据表`
                    : '⚠️ 未读取到数据表（多维表格可能为空）');
                status.style.color = tables.length ? '#6ee7b7' : '#fbbf24';
            }
        } else if (status) {
            const err = String(res.error || '飞书表读取失败');
            const isCredMissing = err.includes('FEISHU_APP_ID') || err.includes('FEISHU_APP_SECRET') || err.includes('缺少');
            if (isCredMissing) {
                safeSetHTML(status, `
                  <div style="padding:10px; border:1px solid rgba(251,191,36,0.5); border-radius:8px; background:rgba(251,191,36,0.08); color:#fbbf24; font-size:12px; line-height:1.7">
                    <div style="font-weight:700; margin-bottom:4px">🔑 未配置飞书应用凭据</div>
                    <div>1. 打开 <code>~/.hermes/.env</code>（不存在就新建）</div>
                    <div>2. 追加两行：</div>
                    <pre style="margin:6px 0; padding:6px 8px; background:rgba(0,0,0,0.35); border-radius:4px; font-size:11px; color:#93c5fd">FEISHU_APP_ID=cli_xxxxxxxxxxxxxxxx
FEISHU_APP_SECRET=xxxxxxxxxxxxxxxxxxxxxx</pre>
                    <div>3. 重启工作台后点击「读取表」重试。</div>
                    <div style="margin-top:6px; color:var(--dim); font-size:11px">未配置时档案仍会保存到本地，可随时回补配置后一键补同步。</div>
                    <button class="btn btn-secondary" style="margin-top:8px; padding:4px 10px; font-size:11px" onclick="loadResourceBitableTables()">🔄 重试读取</button>
                  </div>`);
                status.style.color = '';
            } else {
                safeSetHTML(status, `❌ ${escapeHtml(err)}`);
                status.style.color = '#f87171';
            }
        }
    } catch (e) {
        if (status) {
            safeSetHTML(status, `❌ 飞书表读取异常：${escapeHtml(e.message)}`);
            status.style.color = '#f87171';
        }
    }
}

async function syncResourceProfile(id) {
    const tableId = (document.getElementById('resourceTableSelect') || {}).value || '';
    const profile = resourceProfiles.find(p => p.id === id);
    if (profile) {
        const tableSelect = document.getElementById('resourceTableSelect');
        const targetTable = (tableSelect && tableSelect.selectedOptions && tableSelect.selectedOptions[0]) ? tableSelect.selectedOptions[0].textContent : '按建档类型自动匹配';
        const mediaFiles = Array.isArray(profile.media_files) ? profile.media_files : [];
        const publicCount = Number(profile.public_media_count ?? mediaFiles.filter(m => !m.is_sensitive && m.sync_to_public_bitable !== false).length ?? 0);
        const sensitiveCount = Number(profile.sensitive_media_count ?? mediaFiles.filter(m => m.is_sensitive || m.sync_to_public_bitable === false).length ?? 0);
        if (sensitiveCount > 0) {
            const ok = await confirm(`同步前安全预检：\n\n目标表：${targetTable || '按建档类型自动匹配'}\n公开素材：${publicCount} 个，将同步到资源影像资料\n敏感素材：${sensitiveCount} 个，已排除公开附件同步，仅作内部留存\n\n确认继续同步？`);
            if (!ok) return;
        }
    }
    try {
        const res = await api('resource_sync_profile', { id, table_id: tableId });
        if (res.success) {
            showToast('已同步到飞书多维表格', 'success');
        } else {
            showToast(res.error || '同步失败，已保留本地待同步记录', 'error');
        }
        await refreshResourceProfiles();
        if (res.profile) renderResourceCurrentProfile(res.profile);
    } catch (e) {
        showToast(`同步失败: ${e.message}`, 'error');
    }
}

function getDefaultResourceMediaClassification(fileName = '') {
    const lower = String(fileName || '').toLowerCase();
    if (lower.includes('contract') || lower.includes('hetong') || lower.includes('合同') || lower.includes('权证') || lower.includes('协议')) return 'sensitive_contract';
    if (lower.includes('idcard') || lower.includes('id_card') || lower.includes('card') || lower.includes('身份证') || lower.includes('证件')) return 'sensitive_id';
    if (lower.includes('screen') || lower.includes('screenshot') || lower.includes('chat') || lower.includes('聊天') || lower.includes('截屏')) return 'sensitive_chat';
    return 'business';
}

async function chooseResourceSupplementClassification(fileName = '') {
    const defaultClassification = getDefaultResourceMediaClassification(fileName);
    const input = await window.prompt(
        `请选择补充素材分类：${fileName}\n\n1 = 对外展示图\n2 = 聊天记录（敏感）\n3 = 身份证/证件（敏感）\n4 = 合同/权证（敏感）`,
        defaultClassification === 'business' ? '1' : (defaultClassification === 'sensitive_chat' ? '2' : (defaultClassification === 'sensitive_id' ? '3' : '4'))
    );
    const mapping = { '1': 'business', '2': 'sensitive_chat', '3': 'sensitive_id', '4': 'sensitive_contract' };
    return mapping[String(input || '').trim()] || defaultClassification;
}

function uploadResourceSupplement(profileId) {
    const profile = resourceProfiles.find(p => p.id === profileId);
    if (!profile) {
        showToast('未找到客户档案', 'error');
        return;
    }
    const input = document.createElement('input');
    input.type = 'file';
    input.accept = 'image/*,video/*';
    input.multiple = true;
    input.onchange = async () => {
        const files = Array.from(input.files || []);
        if (!files.length) return;
        showToast(`正在补充识别 ${files.length} 个素材`, 'info');
        let latestProfile = profile;
        let failed = 0;
        let duplicates = 0;
        let added = 0;
        for (const file of files) {
            const form = new FormData();
            form.append('_token', getStudioWriteToken?.() || '');
            form.append('file', file);
            form.append('profile_id', profileId);
            const classification = await chooseResourceSupplementClassification(file.name);
            form.append('classification', classification);
            form.append('notes', classification === 'business' ? '同一客户后续补充公开展示素材' : '同一客户后续补充敏感内档素材');
            try {
                const res = await fetch('/api/resource/upload_supplement', {
                    method: 'POST',
                    headers: { 'X-Agri-Studio-Token': getStudioWriteToken?.() || '' },
                    body: form
                });
                const data = await res.json();
                if (!res.ok || !data.success) throw new Error(data.error || `HTTP ${res.status}`);
                if (data.duplicate) {
                    duplicates += 1;
                } else {
                    added += 1;
                }
                latestProfile = data.profile || latestProfile;
            } catch (e) {
                failed += 1;
                console.error(e);
            }
        }
        const idx = resourceProfiles.findIndex(p => p.id === profileId);
        if (idx >= 0) resourceProfiles[idx] = latestProfile;
        await refreshResourceProfiles();
        renderResourceCurrentProfile(latestProfile);
        let msg = `补充识别完成：新增入库 ${added} 个`;
        if (duplicates > 0) msg += `，自动去重 ${duplicates} 个`;
        if (failed > 0) msg += `，失败 ${failed} 个`;
        msg += '；记得同步飞书更新';
        showToast(msg, failed ? 'warning' : 'success');
    };
    input.click();
}

async function deleteResourceProfile(id) {
    const profile = resourceProfiles.find(p => p.id === id);
    const label = profile ? `${profile.ylh_id || ''} ${profile.customer_name || ''}`.trim() : '该档案';
    if (!await confirm(`确认删除 ${label}？此操作会从本地资源台账移除该客户档案。`)) return;
    try {
        const res = await api('resource_delete_profile', { id });
        if (!res.success) {
            showToast(res.error || '删除失败', 'error');
            return;
        }
        showToast('已删除客户档案', 'success');
        if (resourceCurrentProfileId === id) {
            resourceCurrentProfileId = "";
            renderResourceCurrentProfile(null);
        }
        await refreshResourceProfiles();
    } catch (e) {
        showToast(`删除失败: ${e.message}`, 'error');
    }
}

async function syncAllPendingResourceProfiles() {
    const pending = resourceProfiles.filter(p => !(p.feishu_status || '').includes('已同步'));
    if (!pending.length) {
        showToast('没有待同步记录', 'info');
        return;
    }
    for (const p of pending) {
        await syncResourceProfile(p.id);
    }
}

async function exportResourceProfiles() {
    try {
        const res = await api('resource_export_profiles');
        if (res.success) showToast(`已导出：${res.file_path}`, 'success');
        else showToast(res.error || '导出失败', 'error');
    } catch (e) {
        showToast(`导出失败: ${e.message}`, 'error');
    }
}

function openResourceScreenshot(path) {
    if (!path) {
        showToast('该记录没有截图路径', 'error');
        return;
    }
    const profile = resourceProfiles.find(p => p.screenshot_path === path || (p.media_paths || []).includes(path) || (p.media_files || []).some(m => m.path === path));
    if (profile && profile.id) {
        window.open(`/resource_media?id=${encodeURIComponent(profile.id)}`, '_blank');
    } else {
        showToast('请通过“素材总览”查看受控媒体，已禁止直接打开本地路径', 'warning');
    }
}

// 打开本地 Excel 全景管理台账
async function openMasterLedgerExcel() {
    try {
        const res = await api('resource_open_asset_folder', { type: 'ledger' });
        if (res && res.success) {
            showToast(res.message || '已打开全景台账 Excel', 'success');
        } else {
            showToast(res?.error || '打开失败', 'error');
        }
    } catch (e) {
        showToast(`打开异常: ${e.message}`, 'error');
    }
}

// 打开具体资源的本地自包含资产目录
async function openLocalAssetFolder(ylhId) {
    if (!ylhId) {
        showToast('缺少 YLH 编号', 'error');
        return;
    }
    try {
        const res = await api('resource_open_asset_folder', { type: 'asset', ylh_id: ylhId });
        if (res && res.success) {
            showToast(res.message || '已打开资产目录', 'success');
        } else {
            showToast(res?.error || '打开失败', 'error');
        }
    } catch (e) {
        showToast(`打开异常: ${e.message}`, 'error');
    }
}

async function openResourceMediaGallery(profileId) {
    const profile = resourceProfiles.find(p => p.id === profileId);
    if (!profile) {
        showToast('未找到客户档案', 'error');
        return;
    }
    const count = (profile.media_paths || []).length || (profile.screenshot_path ? 1 : 0);
    if (!count) {
        showToast('该记录没有素材路径', 'error');
        return;
    }
    const mediaFiles = Array.isArray(profile.media_files) ? profile.media_files : [];
    const sensitiveCount = Number(profile.sensitive_media_count ?? mediaFiles.filter(m => m.is_sensitive || m.sync_to_public_bitable === false).length ?? 0);
    if (sensitiveCount > 0) {
        const ok = await confirm(`该档案包含 ${sensitiveCount} 个敏感素材（聊天/证件/合同等）。\n\n默认图库只展示公开素材。是否打开内部查看链接？内部链接 15 分钟后失效，请勿外发。`);
        if (!ok) {
            window.open(`/resource_media?id=${encodeURIComponent(profileId)}`, '_blank');
            return;
        }
        api('resource_media_token', { id: profileId }).then(res => {
            if (!res.success || !res.token) {
                showToast(res.error || '内部查看链接生成失败', 'error');
                return;
            }
            window.open(`/resource_media?id=${encodeURIComponent(profileId)}&show_sensitive=1&token=${encodeURIComponent(res.token)}`, '_blank');
        }).catch(e => showToast(`内部查看链接生成失败: ${e.message}`, 'error'));
        return;
    }
    window.open(`/resource_media?id=${encodeURIComponent(profileId)}`, '_blank');
}

// 自动选择多维表格：根据建档类型自动匹配对应的表格
function autoSelectResourceTable() {
    const categorySelect = document.getElementById('resourceCategorySelect');
    const tableSelect = document.getElementById('resourceTableSelect');
    if (!categorySelect || !tableSelect) return;

    const categoryValue = categorySelect.value;
    if (!categoryValue) {
        // 未选择类型时留在「按建档类型自动匹配」，空 table_id 由后端按类别找表
        tableSelect.selectedIndex = 0;
        return;
    }

    // 建档类型 value → 表格名称映射（含多种可能的写法，方便模糊匹配）
    const tableMapping = {
        'land':      { canonical: '土地信息表',      keywords: ['土地', 'land'] },
        'water':     { canonical: '水域信息表',      keywords: ['水域', 'water'] },
        'farmhouse': { canonical: '农房信息表',      keywords: ['农房', 'farmhouse', 'house'] },
        'farm':      { canonical: '田园农场信息表',  keywords: ['田园', '农场', 'farm'] },
        'facility':  { canonical: '农业设施信息表',  keywords: ['设施', 'facility'] },
        'demand':    { canonical: '需求信息表',      keywords: ['需求', 'demand'] },
    };

    const target = tableMapping[categoryValue];
    if (!target) {
        tableSelect.selectedIndex = 0;
        return;
    }

    // 若下拉框还只有默认那一项 → 先自动拉取表格列表再选
    const hasOnlyDefault = tableSelect.options.length <= 1;
    if (hasOnlyDefault && typeof loadResourceBitableTables === 'function') {
        loadResourceBitableTables().then(() => autoSelectResourceTable());
        return;
    }

    // 精确匹配 → 关键字模糊匹配 → 最后回落到"自动选第一个"
    let matched = -1;
    for (let i = 0; i < tableSelect.options.length; i++) {
        if (tableSelect.options[i].text === target.canonical) { matched = i; break; }
    }
    if (matched === -1) {
        for (let i = 0; i < tableSelect.options.length; i++) {
            const txt = tableSelect.options[i].text || '';
            if (target.keywords.some(k => txt.includes(k))) { matched = i; break; }
        }
    }
    tableSelect.selectedIndex = matched >= 0 ? matched : 0;

    // 状态提示：告诉用户匹配结果
    const status = document.getElementById('resourceBitableStatus');
    if (status) {
        if (matched >= 0) {
            safeSetHTML(status, `✅ 已按建档类型自动选中「${escapeHtml(tableSelect.options[matched].text)}」`);
            status.style.color = '#6ee7b7';
        } else if (tableSelect.options.length > 1) {
            safeSetHTML(status, `⚠️ 未匹配到「${escapeHtml(target.canonical)}」，请手工从下拉框选择`);
            status.style.color = '#fbbf24';
        }
    }
}

async function sendResourceToMatrixPublish(ylhId) {
    try {
        const res = await api('resource_send_to_fast_mix', {
            ylh_id: ylhId,
            mode: 'real_shot_4promos'
        });

        if (res && res.success) {
            let msg = `✅ 已启动《${ylhId}》一鱼四吃 4 条推广视频制作 (#${res.job_id || 'latest'})，正在跳转至增长总控 · 路径 A`;
            showToast(msg, 'success');
            try { await refreshResourceProfiles(); } catch (_) {}
            switchSubTab('content-acquisition', 'content-router');
            setTimeout(() => {
                if (typeof crSwitchModule === 'function') {
                    crSwitchModule('pathA');
                }
                if (typeof initRealShotFourPromosPanel === 'function') {
                    initRealShotFourPromosPanel();
                }
                const panel = document.getElementById('pathARealShotContainer');
                if (panel) panel.scrollIntoView({ behavior: 'smooth' });
            }, 350);
        } else {
            showToast(`❌ 创建失败: ${res.error || '未知错误'}`, 'error');
        }
    } catch (e) {
        showToast(`请求异常: ${e.message}`, 'error');
    }
}

async function feedResourceToCreatorTopic(ylhId) {
    if (!ylhId) return;
    showToast(`正在为资产 ${ylhId} 裂变新选题…`, 'info');
    try {
        const res = await api('resource_feed_to_creator_topic', {
            ylh_id: ylhId,
            platform: 'douyin',
            account_id: '1',
            auto_queue: true
        });
        if (res && res.success) {
            showToast(res.message || `✅ 已为资产 ${ylhId} 裂变选题并入队！正在前往运营助手…`, 'success');
            switchTab('video-ops-assistant');
        } else {
            showToast(`❌ 裂变失败: ${(res && res.error) || '未知错误'}`, 'error');
        }
    } catch (e) {
        showToast(`请求异常: ${e.message}`, 'error');
    }
}

// ==========================================================
// 微信小程序 <-> 产业资源 双向同步入口
// ==========================================================

// 批量拉：小程序里"审核通过、本地还没建档"的商机 → 落到产业资源档案
async function pullPendingFromMiniprogram() {
    if (!await confirm('将从微信小程序批量拉取"审核通过但本地未建档"的商机，是否继续？')) {
        return;
    }
    showToast('正在从小程序拉取…', 'info');
    try {
        const res = await api('resource_pull_pending_from_miniprogram');
        if (!res || !res.success) {
            showToast(`拉取失败: ${(res && res.error) || '未知错误'}`, 'error');
            return;
        }
        showToast(res.message || `已拉取 ${(res.pulled || []).length} 条`, 'success');
        await refreshResourceProfiles();
        // 拉取成功后自动选中第一条新档案，方便立即在收集程度里补录
        if (res.pulled && res.pulled.length) {
            const first = resourceProfiles.find(p => p.id === res.pulled[0].profile_id);
            if (first) renderResourceCurrentProfile(first);
        }
    } catch (e) {
        showToast(`拉取异常: ${e.message}`, 'error');
    }
}

// 单条拉：从档案表格里手动刷新某个已绑定小程序的档案
async function pullResourceFromMiniprogram(customerId) {
    if (!customerId) {
        showToast('缺少小程序客户 ID', 'error');
        return;
    }
    showToast('正在从小程序刷新…', 'info');
    try {
        const res = await api('resource_pull_from_miniprogram', { customer_id: customerId });
        if (!res || !res.success) {
            showToast(`刷新失败: ${(res && res.error) || '未知错误'}`, 'error');
            return;
        }
        showToast(res.merged ? '已从小程序合并最新字段' : '已从小程序建档', 'success');
        const media = res.media || {};
        if (media.downloaded) {
            showToast(`同步下载了 ${media.downloaded} 个客户上传的图片/视频/证件/合同`, 'info');
        }
        if (media.errors && media.errors.length) {
            showToast(`有 ${media.errors.length} 个媒体下载失败，可稍后重试`, 'warning');
        }
        await refreshResourceProfiles();
        if (res.profile) {
            renderResourceCurrentProfileById(res.profile.id);
        }
    } catch (e) {
        showToast(`刷新异常: ${e.message}`, 'error');
    }
}

// 单条推：把本地补录后的档案 → 反向刷回小程序
async function pushResourceToMiniprogram(profileId, forceCreate = false) {
    if (!profileId) return;
    const profile = resourceProfiles.find(p => p.id === profileId);
    if (!profile) {
        showToast('未找到本地档案', 'error');
        return;
    }
    const hasRef = profile.miniprogram_ref && profile.miniprogram_ref.customer_id;
    if (!hasRef && !forceCreate) {
        if (!await confirm('这份档案还没有绑定小程序记录，是否在小程序里为它新建一条?')) {
            return;
        }
        forceCreate = true;
    }
    showToast('正在同步到小程序…', 'info');
    try {
        const res = await api('resource_push_to_miniprogram', { id: profileId, force_create: forceCreate });
        if (!res || !res.success) {
            showToast(`同步失败: ${(res && res.error) || '未知错误'}`, 'error');
            return;
        }
        showToast(res.created ? '已在小程序新建对应记录' : '已把最新字段推送到小程序', 'success');
        await refreshResourceProfiles();
    } catch (e) {
        showToast(`同步异常: ${e.message}`, 'error');
    }
}

// 一键发布：先预览（脱敏后的字段 + 可勾选素材），确认后上传素材并写入小程序，新记录进待审核
function closeMiniprogramPublishPreview() {
    const el = document.getElementById('mpPublishOverlay');
    if (el) el.remove();
}

async function openMiniprogramPublishPreview(profileId) {
    if (!profileId) return;
    closeMiniprogramPublishPreview();
    showToast('正在生成发布预览…', 'info');
    let pv;
    try {
        pv = await api('resource_mp_publish_preview', { id: profileId });
    } catch (e) {
        showToast(`预览异常: ${e.message}`, 'error');
        return;
    }
    if (!pv || !pv.success) {
        showToast(`预览失败: ${(pv && pv.error) || '未知错误'}`, 'error');
        return;
    }
    const esc = escapeHtml;
    const m = pv.media || {};
    const modeText = { create: '新建一条小程序记录', update: '更新已关联的小程序记录', link_update: '小程序里已有同编号记录，关联后更新' }[pv.mode] || pv.mode;
    const fieldOrder = ['标题', '区位', '面积', '价格', '流转方式', '描述', '联系人', '电话', '微信'];
    const fieldRows = Object.entries(pv.fields || {}).sort((a, b) => {
        const ia = fieldOrder.indexOf(a[0]), ib = fieldOrder.indexOf(b[0]);
        return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib);
    }).map(([k, v]) => `
        <tr><td style="color:var(--dim); white-space:nowrap; padding:4px 10px 4px 0; vertical-align:top">${esc(k)}</td>
        <td style="padding:4px 0; white-space:pre-wrap; word-break:break-all">${v ? esc(String(v)) : '<span style="color:var(--dim)">（空）</span>'}</td></tr>`).join('');
    const mediaCard = (it, kind) => {
        const meta = kind === 'video' ? `视频 ${it.size_mb}MB` : `${it.width || '?'}×${it.height || '?'}`;
        const thumb = it.thumb
            ? (kind === 'video'
                ? `<video src="${esc(it.thumb)}" preload="metadata" muted style="width:100%; height:90px; object-fit:cover; background:#000; border-radius:6px"></video>`
                : `<img src="${esc(it.thumb)}" loading="lazy" style="width:100%; height:90px; object-fit:cover; border-radius:6px">`)
            : `<div style="height:90px; display:flex; align-items:center; justify-content:center; background:rgba(0,0,0,0.3); border-radius:6px; font-size:11px; color:var(--dim)">无预览</div>`;
        return `<label style="display:block; width:132px; cursor:pointer; font-size:10px; color:var(--dim)">
            ${thumb}
            <div style="display:flex; gap:4px; align-items:center; margin-top:4px">
                <input type="checkbox" class="mp-pub-pick" data-kind="${kind}" value="${esc(it.path)}" ${it.selected ? 'checked' : ''}>
                <span style="overflow:hidden; text-overflow:ellipsis; white-space:nowrap" title="${esc(it.name)}">${esc(meta)}</span>
            </div></label>`;
    };
    const imgs = (m.images || []).map(it => mediaCard(it, 'image')).join('');
    const vids = (m.videos || []).map(it => mediaCard(it, 'video')).join('');
    const skipped = (m.skipped || []).map(s => `<li>${esc(s.name)}：${esc(s.reason)}</li>`).join('');
    const list = (arr, color) => arr.length ? `<ul style="margin:6px 0 0 18px; padding:0; color:${color}; font-size:12px">${arr.map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : '';

    const overlay = document.createElement('div');
    overlay.id = 'mpPublishOverlay';
    overlay.style.cssText = 'position:fixed; inset:0; z-index:9999; background:rgba(0,0,0,0.6); display:flex; align-items:center; justify-content:center; padding:16px';
    overlay.innerHTML = `
      <div style="background:var(--card, #111827); color:var(--text, #e5e7eb); border:1px solid rgba(255,255,255,0.1); border-radius:14px; width:min(860px, 100%); max-height:90vh; overflow:auto; padding:18px 20px">
        <div style="display:flex; justify-content:space-between; align-items:center; gap:8px">
            <div style="font-size:15px; font-weight:700">🚀 发布到小程序 · ${esc(pv.ylh_id || '')}</div>
            <button class="btn btn-secondary" onclick="closeMiniprogramPublishPreview()" style="padding:3px 10px; font-size:12px">关闭</button>
        </div>
        <div style="font-size:12px; color:var(--dim); margin-top:6px">
            本次操作：${esc(modeText)}${pv.customer_id ? `（${esc(pv.customer_id)}）` : ''}
            · 当前状态：${esc(pv.status_now || '未上小程序')} → 发布后：<b style="color:#fbbf24">${esc(pv.status_after || '')}</b>
        </div>
        <div style="font-size:12px; color:#fbbf24; margin-top:6px">从工作台发布不经过小程序自带的内容安全检查，请逐项看过下面的文字和图片再确认。新记录要在小程序后台审核通过后才会对外显示。</div>
        ${list(pv.errors || [], '#f87171')}
        ${list(pv.warnings || [], '#fbbf24')}
        <div style="font-size:13px; font-weight:600; margin:14px 0 6px">对外显示的文字（已去掉镇以下地名）</div>
        <table style="font-size:12px; border-collapse:collapse; width:100%">${fieldRows}</table>
        ${(pv.hidden_places || []).length ? `<div style="font-size:11px; color:var(--dim); margin-top:4px">已隐去：${esc(pv.hidden_places.join('、'))}</div>` : ''}
        ${pv.other_field_count ? `<div style="font-size:11px; color:var(--dim); margin-top:4px">另有 ${pv.other_field_count} 个分类、配套类字段一并写入。</div>` : ''}
        <div style="font-size:13px; font-weight:600; margin:14px 0 6px">素材
            <span style="font-weight:400; font-size:11px; color:var(--dim)">小程序已有图片 ${(m.existing_images || []).length} 张、视频 ${(m.existing_videos || []).length} 个（保留不动）；本次还能加图片 ${m.image_room || 0} 张、视频 ${m.video_room || 0} 个，超出的勾了也不传</span></div>
        ${imgs ? `<div style="display:flex; flex-wrap:wrap; gap:10px">${imgs}</div>` : '<div style="font-size:12px; color:var(--dim)">没有新的可公开图片</div>'}
        ${vids ? `<div style="display:flex; flex-wrap:wrap; gap:10px; margin-top:10px">${vids}</div>` : ''}
        ${skipped ? `<details style="margin-top:8px; font-size:12px; color:var(--dim)"><summary>不能上传的素材 ${(m.skipped || []).length} 个</summary><ul style="margin:6px 0 0 18px; padding:0">${skipped}</ul></details>` : ''}
        <div style="display:flex; justify-content:flex-end; gap:8px; margin-top:16px">
            <button class="btn btn-secondary" onclick="closeMiniprogramPublishPreview()" style="padding:6px 14px; font-size:12px">取消</button>
            <button class="btn btn-primary" id="mpPublishConfirmBtn" ${pv.can_publish ? '' : 'disabled'} onclick="confirmMiniprogramPublish('${esc(profileId)}')" style="padding:6px 14px; font-size:12px">${pv.can_publish ? '确认发布' : '有错误，不能发布'}</button>
        </div>
      </div>`;
    overlay.addEventListener('click', (ev) => { if (ev.target === overlay) closeMiniprogramPublishPreview(); });
    document.body.appendChild(overlay);
}

async function confirmMiniprogramPublish(profileId) {
    const btn = document.getElementById('mpPublishConfirmBtn');
    const picks = Array.from(document.querySelectorAll('#mpPublishOverlay .mp-pub-pick:checked')).map(x => x.value);
    if (btn) { btn.disabled = true; btn.textContent = '正在上传素材并写入小程序…'; }
    try {
        const res = await api('resource_publish_to_miniprogram', { id: profileId, selected_paths: picks });
        if (!res || !res.success) {
            showToast(`发布失败: ${(res && res.error) || '未知错误'}`, 'error');
            if (btn) { btn.disabled = false; btn.textContent = '重试发布'; }
            return;
        }
        closeMiniprogramPublishPreview();
        const errs = (res.upload_errors || []).length;
        showToast(`${res.created ? '已新建小程序记录' : '已更新小程序记录'}，状态：${res.status || ''}；上传 ${res.uploaded || 0} 个素材${errs ? `，失败 ${errs} 个` : ''}`, errs ? 'warning' : 'success');
        await refreshResourceProfiles();
        if (typeof renderResourceCurrentProfileById === 'function') renderResourceCurrentProfileById(profileId);
    } catch (e) {
        showToast(`发布异常: ${e.message}`, 'error');
        if (btn) { btn.disabled = false; btn.textContent = '重试发布'; }
    }
}

async function delistResourceFromMiniprogram(profileId) {
    if (!profileId) return;
    if (!await confirm('把这条资源在小程序上下架？\n下架后状态改为“已归档”，前台不再显示；记录和素材都保留，之后可以重新发布。')) return;
    try {
        const res = await api('resource_delist_from_miniprogram', { id: profileId });
        if (!res || !res.success) {
            showToast(`下架失败: ${(res && res.error) || '未知错误'}`, 'error');
            return;
        }
        showToast('已在小程序下架（已归档）', 'success');
        await refreshResourceProfiles();
    } catch (e) {
        showToast(`下架异常: ${e.message}`, 'error');
    }
}

// 人工绑定：把当前本地档案与一个已存在的小程序客户 ID 建立映射
async function linkResourceToMiniprogram(profileId) {
    if (!profileId) return;
    const customerId = ((await window.prompt('请输入小程序客户 ID（格式如 lands:xxx 或 demand_info:xxx）：')) || '').trim();
    if (!customerId) return;
    try {
        const res = await api('resource_link_miniprogram', { id: profileId, customer_id: customerId });
        if (!res || !res.success) {
            showToast(`绑定失败: ${(res && res.error) || '未知错误'}`, 'error');
            return;
        }
        showToast('已完成绑定，之后可以直接双向同步了', 'success');
        await refreshResourceProfiles();
    } catch (e) {
        showToast(`绑定异常: ${e.message}`, 'error');
    }
}

// ==========================================================
// 资源视频全案：生成 / 编辑 / 导入混剪
// ==========================================================

// 每个 profile 生成的 plans 缓存在 window.__resourcePlansCache[profileId] 里
if (typeof window.__resourcePlansCache === 'undefined') {
    try {
        window.__resourcePlansCache = JSON.parse(localStorage.getItem('agri_resource_plans_cache')) || {};
    } catch (e) {
        window.__resourcePlansCache = {};
    }
}

function _saveResourcePlansCache() {
    try {
        localStorage.setItem('agri_resource_plans_cache', JSON.stringify(window.__resourcePlansCache));
    } catch (e) {
        console.warn('Failed to save plans cache to localStorage', e);
    }
}

async function generateResourcePlans(profileId) {
    if (!profileId) return;
    const countInput = document.getElementById(`resourcePlanCount_${profileId}`);
    const planCount = Math.max(1, Math.min(20, parseInt((countInput && countInput.value) || '6', 10) || 6));
    const listEl = document.getElementById(`resourcePlansList_${profileId}`);
    safeSetHTML(listEl, `<div style="color:var(--dim); font-size:12px; text-align:center; padding:14px">⏳ 正在生成 ${planCount} 条视频全案，请稍候（10~30 秒）…</div>`);
    try {
        const res = await api('resource_generate_plans', { id: profileId, plan_count: planCount });
        if (!res || !res.success) {
            safeSetHTML(listEl, `<div style="color:var(--danger); font-size:12px; padding:12px">生成失败：${escapeHtml((res && res.error) || '未知错误')}</div>`);
            return;
        }
        window.__resourcePlansCache[profileId] = res.plans || [];
        _saveResourcePlansCache();
        renderResourcePlansList(profileId);
        showToast(`已生成 ${(res.plans || []).length} 条视频全案，可修改后导入混剪`, 'success');
    } catch (e) {
        safeSetHTML(listEl, `<div style="color:var(--danger); font-size:12px; padding:12px">生成异常：${escapeHtml(e.message)}</div>`);
    }
}

function renderResourcePlansList(profileId) {
    const listEl = document.getElementById(`resourcePlansList_${profileId}`);
    if (!listEl) return;
    const plans = window.__resourcePlansCache[profileId] || [];
    if (!plans.length) {
        safeSetHTML(listEl, `<div style="color:var(--dim); font-size:12px; text-align:center; padding:14px">还没有生成，点上面的"自动生成全案"按钮试试。</div>`);
        return;
    }
    safeSetHTML(listEl, plans.map((p, idx) => `
        <div style="border:1px solid rgba(255,255,255,0.06); border-radius:8px; padding:10px; background:rgba(0,0,0,0.18)">
            <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; margin-bottom:6px">
                <div style="font-size:11px; color:#fbbf24">全案 #${idx + 1}</div>
                <div style="display:flex; gap:6px">
                    <button onclick="sendOneResourcePlanToFastMix('${escapeHtml(profileId)}', ${idx})" class="btn btn-primary" style="padding:3px 8px; font-size:11px">📥 导入混剪</button>
                    <button onclick="removeResourcePlan('${escapeHtml(profileId)}', ${idx})" class="btn btn-danger" style="padding:3px 8px; font-size:11px">删除</button>
                </div>
            </div>
            <input type="text" data-plan-field="title" data-plan-idx="${idx}"
                oninput="updateResourcePlan('${escapeHtml(profileId)}', ${idx}, 'title', this.value)"
                value="${escapeHtml(p.title || '')}"
                placeholder="视频标题"
                style="width:100%; margin-bottom:6px; padding:6px 8px; background:rgba(0,0,0,0.28); border:1px solid var(--border); border-radius:6px; color:var(--text); font-size:12px; font-weight:700">
            <textarea data-plan-field="content" data-plan-idx="${idx}"
                oninput="updateResourcePlan('${escapeHtml(profileId)}', ${idx}, 'content', this.value)"
                placeholder="视频文案"
                style="width:100%; min-height:80px; margin-bottom:6px; padding:6px 8px; background:rgba(0,0,0,0.28); border:1px solid var(--border); border-radius:6px; color:var(--text); font-size:12px; resize:vertical">${escapeHtml(p.content || '')}</textarea>
            <input type="text" data-plan-field="hashtags" data-plan-idx="${idx}"
                oninput="updateResourcePlan('${escapeHtml(profileId)}', ${idx}, 'hashtags', this.value)"
                value="${escapeHtml((p.hashtags || []).join(' '))}"
                placeholder="话题标签，空格分隔，如 #成都农业 #土地流转"
                style="width:100%; padding:6px 8px; background:rgba(0,0,0,0.28); border:1px solid var(--border); border-radius:6px; color:#93c5fd; font-size:11px">
        </div>
    `).join(''));
}

function updateResourcePlan(profileId, idx, field, value) {
    const plans = window.__resourcePlansCache[profileId] || [];
    if (idx < 0 || idx >= plans.length) return;
    if (field === 'hashtags') {
        plans[idx][field] = String(value || '').split(/[\s,，、]+/).filter(Boolean).map(t => t.startsWith('#') ? t : `#${t}`);
    } else {
        plans[idx][field] = value || '';
    }
    _saveResourcePlansCache();
}

function removeResourcePlan(profileId, idx) {
    const plans = window.__resourcePlansCache[profileId] || [];
    if (idx < 0 || idx >= plans.length) return;
    plans.splice(idx, 1);
    _saveResourcePlansCache();
    renderResourcePlansList(profileId);
}

async function sendOneResourcePlanToFastMix(profileId, idx) {
    const plans = window.__resourcePlansCache[profileId] || [];
    if (idx < 0 || idx >= plans.length) return;
    const one = plans[idx];
    if (!one || (!one.title && !one.content)) {
        showToast('这条全案标题和文案都是空的，无法导入', 'error');
        return;
    }
    try {
        await importResourcePlansIntoFastMixTable(profileId, [one]);
        showToast(`✅ 已导入 1 条到「文案与素材配置 · 标题与文案」`, 'success');
    } catch (e) {
        showToast(`导入失败：${e.message}`, 'error');
    }
}

async function sendAllResourcePlansToFastMix(profileId) {
    const plans = window.__resourcePlansCache[profileId] || [];
    if (!plans.length) {
        showToast('还没有生成任何全案，请先点击「✨ 自动生成全案」', 'error');
        return;
    }
    const profile = resourceProfiles.find(p => p.id === profileId);
    const title = (profile && profile.title) || '当前资源';
    const ylhId = (profile && profile.ylh_id) || '';

    if (!await confirm(`【矩阵发布派单与交接确认】\n\n确定要将【${ylhId} · ${title}】的详细资产信息、${plans.length} 条视频全案、以及产业资源库内的全部公开实景图/视频素材，正式移交给「账号管理与视频分发机器人（@agri-matrix）」进行排期制作与矩阵发布吗？`)) {
        return;
    }

    showToast('正在向矩阵分发机器人交接全套资产与素材…', 'info');
    try {
        // 1. 后端业务派单：调用现有支持的 resource_plans_to_fast_mix 创建混剪任务与绑定公开素材
        const res = await api('resource_plans_to_fast_mix', {
            id: profileId,
            rows: plans
        });

        if (!res || !res.success) {
            throw new Error((res && res.error) || '派单失败');
        }

        const jobId = res.job?.job_id || res.job?.id || '';
        const materialCount = res.material_count || 0;

        // 2. 将全案文案同时预填入前端混剪表格并跳转，方便直观查看
        try {
            await importResourcePlansIntoFastMixTable(profileId, plans);
        } catch (e) {
            console.warn('[混剪表格填充提示]', e);
        }

        showToast(`🎉 已成功移交矩阵官！创建混剪任务 #${jobId}，关联 ${materialCount} 个实景素材！`, 'success');
    } catch (e) {
        showToast(`交接失败：${e.message}`, 'error');
    }
}

// 把资源全案条目 append 到 AI 极速混剪的"标题与文案"表格（FAST_MIX_ROWS），
// 然后切换页签到"内容生产 → AI矩阵混剪发布 → 文案与素材配置"。
async function importResourcePlansIntoFastMixTable(profileId, rows) {
    const profile = resourceProfiles.find(p => p.id === profileId || p.ylh_id === profileId);
    const category = (profile && profile.category) || '';
    const categoryLabel = (profile && profile.category_label) || '产业资源';

    // 提取当前档案名下的真实公开多媒体素材（优先视频，其次图片，排除敏感隔离凭证）
    const mediaFiles = Array.isArray(profile && profile.media_files) ? profile.media_files : [];
    const realMediaPaths = mediaFiles
        .filter(m => {
            if (!m || !m.path) return false;
            if (m.is_sensitive === true || m.public_visible === false) return false;
            const cls = String(m.classification || '').toLowerCase();
            if (cls.startsWith('sensitive')) return false;
            return true;
        })
        .sort((a, b) => {
            // 真实视频排在最前，高清实拍图片其次
            const aVid = String(a.media_type || '').toLowerCase() === 'video' ? 0 : 1;
            const bVid = String(b.media_type || '').toLowerCase() === 'video' ? 0 : 1;
            return aVid - bVid;
        })
        .map(m => m.path);

    // 把资源全案条目转成 fastmix row 结构
    const converted = (rows || []).map(r => {
        const title = String(r.title || '').trim();
        const copy = String(r.content || r.copywriting || '').trim();
        const tags = Array.isArray(r.hashtags) ? r.hashtags
            : String(r.hashtags || '').split(/[\s,，、]+/).filter(Boolean);
        const topic = tags.map(t => t.startsWith('#') ? t : `#${t}`).join(' ') || `#${categoryLabel}`;
        const ylhId = (profile && profile.ylh_id) ? profile.ylh_id : '';
        return {
            title,
            copywriting: copy,
            topic,
            // 真实资源素材专属标记
            material_tag: realMediaPaths.length ? '真实地块实勘' : '',
            platform: '',
            account_role: '',
            content_goal: '曝光',
            hook: (copy.split('。')[0] || copy.slice(0, 30)),
            ylh_id: ylhId,
            cover_number: ylhId,
            raw: {
                resource_id: ylhId,
                cover_number: ylhId,
                material_paths: realMediaPaths,
                material_source: 'real_profile_primary',
                requires_real_material: realMediaPaths.length > 0,
                material_source_mode: 'real',
                path_lane: 'real'
            }
        };
    }).filter(r => r.title || r.copywriting);
    if (!converted.length) throw new Error('没有有效的行可导入');

    // 切换到"AI矩阵混剪发布"子页（直接传子页 id，switchTab 会自动激活其父级 content-factory）
    console.log('[资源→混剪] 开始跳转到 ai-fast-mix');
    if (typeof switchTab === 'function') {
        await switchTab('content-acquisition');
    }
    if (typeof goMatrixSub === 'function') {
        await goMatrixSub('ai-fast-mix');
    } else if (typeof switchSubTab === 'function') {
        await switchSubTab('content-acquisition', 'ai-fast-mix');
    }
    // 兜底：直接调 loadSingleTabHtml，防止 switchTab 里的 storage 逻辑没走到懒加载
    if (typeof window.loadSingleTabHtml === 'function') {
        try { await window.loadSingleTabHtml('ai-fast-mix'); } catch (e) { console.warn('loadSingleTabHtml 失败', e); }
    }

    // AI矩阵混剪发布的子页签是懒加载的，等待 fastMixAddRow / fastMixRenderRows 就绪
    // 首次加载 fetch html + init 可能需要几秒到十几秒，最多等 20 秒
    const ready = await waitForFastMixReady(20000);
    console.log('[资源→混剪] fastMix 就绪:', ready, ' 函数:', typeof window.fastMixAddRow);
    if (!ready) {
        throw new Error('矩阵混剪发布页尚未加载完成，请手动点开该页签后重试');
    }

    // 确保切换到专家模式，展开文案与素材表格
    if (typeof window.setFastMixMode === 'function') {
        window.setFastMixMode('expert');
    }

    // 通过 fastMixAddRow(row) 把每条 append 进去（内部会自动 render）
    // fastMixAddRow 会保留占位空行，我们在开始前先清空可能存在的空模板行
    const rowsList = document.getElementById('fastMixRows');
    if (rowsList && rowsList.children.length === 1) {
        const first = rowsList.children[0];
        const inputs = first.querySelectorAll('textarea, input');
        const allEmpty = Array.from(inputs).every(el => !(el.value || '').trim());
        if (allEmpty && typeof window.fastMixClearRows === 'function') {
            window.fastMixClearRows();
        }
    }
    // 避免重复导入：如果当前表格里已经存在同标题文案，采用覆盖/去重策略，而不是无限盲目追加
    if (typeof window.fastMixReplaceRows === 'function' && Array.isArray(window.FAST_MIX_ROWS)) {
        // 如果当前表格已有该资源的行，提示并整批替换为最新全案
        const existingTitles = new Set(converted.map(r => r.title));
        const filteredOld = window.FAST_MIX_ROWS.filter(r => !existingTitles.has(r.title));
        window.fastMixReplaceRows([...filteredOld, ...converted]);
    } else {
        converted.forEach(row => {
            window.fastMixAddRow(row);
        });
    }

    // 自动联动填充混剪页面的封面固定主标题、副标题与真实编号，避免回退到默认模板
    try {
        const coverFixedTitleEl = document.getElementById('coverFixedTitle');
        const coverFixedSubtitleEl = document.getElementById('coverFixedSubtitle') || document.getElementById('coverSubtitle');
        const coverNumberTextEl = document.getElementById('coverNumberText') || document.getElementById('coverNumber');
        
        if (profile) {
            // 根据辉哥要求：不再自动填入输入框，而是“全出来的位置留空自动填充”
            // 即保持输入框为空，由后台根据传入的编号动态从档案库提取
            if (coverFixedTitleEl) coverFixedTitleEl.value = '';
            if (coverFixedSubtitleEl) coverFixedSubtitleEl.value = '';
            if (coverNumberTextEl) coverNumberTextEl.value = '';
            
            if (typeof window.updateLiveMockup === 'function') window.updateLiveMockup();
            if (typeof window.saveCoverOutroConfig === 'function') window.saveCoverOutroConfig(false);
        }
    } catch (e) {
        console.warn('联动封面标题失败:', e);
    }

    // 切换到"文案与素材配置"子子页
    if (typeof window.switchFastMixSubTab === 'function') {
        window.switchFastMixSubTab('content');
    }
    // 滚动到"标题与文案"表格并高亮反馈
    setTimeout(() => {
        const anchor = document.getElementById('fastMixRows');
        if (anchor && anchor.scrollIntoView) {
            anchor.scrollIntoView({ behavior: 'smooth', block: 'center' });
            anchor.style.transition = 'box-shadow 0.4s ease';
            anchor.style.boxShadow = '0 0 0 3px #10b981, 0 0 20px rgba(16,185,129,0.35)';
            setTimeout(() => {
                if (anchor) anchor.style.boxShadow = '';
            }, 2500);
        }
    }, 300);
}

function waitForFastMixReady(timeoutMs = 12000) {
    return new Promise(resolve => {
        const start = Date.now();
        const tick = () => {
            // 只要全局有 fastMixAddRow 与 fastMixRenderRows 就算就绪
            if (typeof window.fastMixAddRow === 'function' && typeof window.fastMixRenderRows === 'function') {
                return resolve(true);
            }
            if (Date.now() - start >= timeoutMs) return resolve(false);
            setTimeout(tick, 120);
        };
        tick();
    });
}

// 把当前 profile 的资源视频全案导出到本地 Excel 文件（~/Downloads/产业资源全案/...xlsx）
async function exportResourcePlansToExcel(profileId) {
    const plans = (window.__resourcePlansCache && window.__resourcePlansCache[profileId]) || [];
    if (!plans.length) {
        showToast('还没有生成任何全案，无法导出', 'error');
        return;
    }
    const profile = resourceProfiles.find(p => p.id === profileId);
    const ylhId = (profile && profile.ylh_id) || profileId;
    const categoryLabel = (profile && profile.category_label) || '产业资源';
    try {
        showToast('正在生成 Excel …', 'info');
        const res = await api('resource_export_plans_excel', {
            plans,
            ylh_id: ylhId,
            category_label: categoryLabel,
        });
        if (res && res.success) {
            const path = res.file_path || '';
            showToast(`✅ Excel 已导出：${path}`, 'success');
            // 弹出提示，让用户可以拷贝完整路径
            try { alert('Excel 已保存到：\n' + path); } catch (_) {}
        } else {
            showToast(`导出失败：${(res && res.error) || '未知错误'}`, 'error');
        }
    } catch (e) {
        showToast(`导出异常：${e.message}`, 'error');
    }
}

// ==========================================
// 📱 真实资产微信朋友圈九宫格图文全案（中间模块核心引擎）
// ==========================================
window.__momentsCache = window.__momentsCache || {};
window.__momentsRefreshCounter = window.__momentsRefreshCounter || {};

function updateMomentsModuleForProfile(profile) {
    const labelEl = document.getElementById('momentsTargetLabel');
    if (!profile) {
        if (labelEl) labelEl.textContent = '暂无选中资产（请在下方台账选择任意标的）';
        return;
    }
    if (labelEl) {
        const cat = profile.category_label || '产业标的';
        safeSetHTML(labelEl, `
            <span style="font-family:monospace; color:#047857; background:#dcfce7; border:1px solid #86efac; padding:1px 6px; border-radius:4px; margin-right:4px; font-weight:700">${escapeHtml(profile.ylh_id)}</span>
            <span style="color:#f8fafc; font-weight:700">${escapeHtml(profile.title || profile.customer_name || '真实资产标的')}</span>
            <span style="color:#94a3b8; font-size:11px">(${escapeHtml(cat)} · ${escapeHtml(profile.area || '面积面议')})</span>
        `);
    }

    // 若缓存已有该档案的九宫格生成结果，直接呈现；若无则呈现就绪引导卡
    if (window.__momentsCache && window.__momentsCache[profile.id]) {
        renderMomentsGridResult(profile.id, window.__momentsCache[profile.id]);
    } else {
        const container = document.getElementById('momentsGridContainer');
        if (container) {
            safeSetHTML(container, `
                <div style="color:var(--dim); font-size:12px; text-align:center; padding:28px 18px; background:rgba(0,0,0,0.18); border-radius:10px; border:1px dashed rgba(16,185,129,0.28)">
                    <div style="font-size:14px; font-weight:700; color:#86efac; margin-bottom:6px">标的【${escapeHtml(profile.ylh_id)} · ${escapeHtml(profile.title || profile.customer_name)}】已就绪！</div>
                    <div style="line-height:1.6">点击上方「<strong style="color:#86efac">✨ 一键制作九宫格</strong>」，系统将自动匹配资产素材库中的<strong>实拍图片与视频高清关键帧</strong>，只用档案里写明的信息（面积、报价、租期、水电路、限制等）生成 9 张 1080x1080 卡片与配套朋友圈文案，档案没写的一律标“请私聊核实”。</div>
                </div>
            `);
        }
    }
}

async function openResourceMomentsModal(profileId) {
    if (!profileId) return;
    try {
        await renderResourceCurrentProfileById(profileId);
        setTimeout(() => {
            const sec = document.getElementById('resourceMomentsModule');
            if (sec) {
                sec.scrollIntoView({ behavior: 'smooth', block: 'start' });
                sec.style.transition = 'box-shadow 0.4s ease, border-color 0.4s ease';
                sec.style.borderColor = '#10b981';
                sec.style.boxShadow = '0 0 0 2px #10b981, 0 0 24px rgba(16,185,129,0.35)';
                setTimeout(() => {
                    if (sec) {
                        sec.style.boxShadow = '';
                        sec.style.borderColor = 'rgba(16,185,129,0.3)';
                    }
                }, 2500);
            }
            if (!window.__momentsCache[profileId]) {
                generateMomentsGrid(profileId);
            } else {
                renderMomentsGridResult(profileId, window.__momentsCache[profileId]);
            }
        }, 200);
    } catch (e) {
        console.error('打开朋友圈九宫格失败:', e);
    }
}

async function generateMomentsGrid(profileId = null, perspective = null) {
    const activeId = profileId || resourceCurrentProfileId || (getActiveResourceProfile ? (getActiveResourceProfile() || {}).id : null);
    if (!activeId) {
        showToast('请先在下方台账选择一个资产档案', 'error');
        return;
    }
    const container = document.getElementById('momentsGridContainer');
    const sel = document.getElementById('momentsPerspectiveSelect');
    const selectedPerspective = perspective || (sel ? sel.value : 'practical_profit');

    if (container) {
        safeSetHTML(container, `
            <div style="text-align:center; padding:36px 20px; background:rgba(0,0,0,0.22); border-radius:10px; border:1px dashed rgba(16,185,129,0.4)">
                <div style="font-size:28px; margin-bottom:10px; animation:spin 1.5s linear infinite">⏳</div>
                <div style="font-weight:700; color:#86efac; font-size:14px; margin-bottom:6px">正在从公开素材库抽取图片和视频截图...</div>
                <div style="color:var(--dim); font-size:12px">提取流转面积、租金年限、水电路通达实况，合成 9 张 1080x1080 高清卡片与配套朋友圈文案</div>
            </div>
        `);
    }

    try {
        const counter = window.__momentsRefreshCounter[activeId] || 0;
        const res = await api('resource_moments_grid_generate', {
            id: activeId,
            perspective: selectedPerspective,
            refresh_counter: counter
        });
        if (res && res.success) {
            window.__momentsCache[activeId] = res;
            if (sel && res.perspective) sel.value = res.perspective;
            renderMomentsGridResult(activeId, res);
            showToast('✅ 朋友圈九宫格图文全案制作成功！已自动匹配实拍素材', 'success');
        } else {
            const err = (res && res.error) || '未知错误';
            if (container) {
                safeSetHTML(container, `<div style="color:var(--danger); padding:16px; text-align:center; background:rgba(239,68,68,0.1); border-radius:8px">生成失败: ${escapeHtml(err)}</div>`);
            }
            showToast('生成失败: ' + err, 'error');
        }
    } catch (e) {
        if (container) {
            safeSetHTML(container, `<div style="color:var(--danger); padding:16px; text-align:center; background:rgba(239,68,68,0.1); border-radius:8px">网络或服务端异常: ${escapeHtml(e.message)}</div>`);
        }
        showToast('生成异常: ' + e.message, 'error');
    }
}

async function refreshMomentsGrid(profileId = null) {
    const activeId = profileId || resourceCurrentProfileId || (getActiveResourceProfile ? (getActiveResourceProfile() || {}).id : null);
    if (!activeId) {
        showToast('请先在下方台账选择一个资产档案', 'error');
        return;
    }
    const container = document.getElementById('momentsGridContainer');
    window.__momentsRefreshCounter[activeId] = (window.__momentsRefreshCounter[activeId] || 0) + 1;
    const counter = window.__momentsRefreshCounter[activeId];

    if (container) {
        safeSetHTML(container, `
            <div style="text-align:center; padding:36px 20px; background:rgba(0,0,0,0.22); border-radius:10px; border:1px dashed rgba(251,191,36,0.4)">
                <div style="font-size:28px; margin-bottom:10px">🔄</div>
                <div style="font-weight:700; color:#fbbf24; font-size:14px; margin-bottom:6px">正在轮换切入视角与素材组合，重新制作全新一套九宫格图集与文案...</div>
                <div style="color:var(--dim); font-size:12px">换一套视角，并从公开素材库里另抽一批图片和视频截图</div>
            </div>
        `);
    }

    try {
        const res = await api('resource_moments_grid_refresh', {
            id: activeId,
            refresh_counter: counter
        });
        if (res && res.success) {
            window.__momentsCache[activeId] = res;
            const sel = document.getElementById('momentsPerspectiveSelect');
            if (sel && res.perspective) sel.value = res.perspective;
            renderMomentsGridResult(activeId, res);
            showToast(`🔄 已切换至 ${res.perspective_name} 并重新制作发圈全案！`, 'success');
        } else {
            const err = (res && res.error) || '未知错误';
            if (container) {
                safeSetHTML(container, `<div style="color:var(--danger); padding:16px; text-align:center; background:rgba(239,68,68,0.1); border-radius:8px">刷新失败: ${escapeHtml(err)}</div>`);
            }
            showToast('刷新失败: ' + err, 'error');
        }
    } catch (e) {
        if (container) {
            safeSetHTML(container, `<div style="color:var(--danger); padding:16px; text-align:center; background:rgba(239,68,68,0.1); border-radius:8px">刷新异常: ${escapeHtml(e.message)}</div>`);
        }
        showToast('刷新异常: ' + e.message, 'error');
    }
}

function renderCachedMomentsGrid(profileId) {
    if (!profileId) return;
    const data = window.__momentsCache && window.__momentsCache[profileId];
    if (data) {
        renderMomentsGridResult(profileId, data);
        const sel = document.getElementById('momentsPerspectiveSelect');
        if (sel && data.perspective) sel.value = data.perspective;
    }
}

function renderMomentsGridResult(profileId, data) {
    const container = document.getElementById('momentsGridContainer');
    if (!container || !data) return;

    const cards = data.cards || [];
    const collageUrl = data.preview_collage_url || '';
    const zipUrl = data.download_zip_url || '';
    const copywriting = data.copywriting || '';
    const perspectiveName = data.perspective_name || '';
    const stampText = data.stamp_text || '实勘验真';
    const matchedSummary = data.matched_summary || '已自动匹配素材库图片与视频关键帧';

    // 9 张独立卡片网格
    const cardsHtml = cards.map((c, i) => `
        <div style="position:relative; background:rgba(0,0,0,0.35); border:1px solid ${c.is_c_spot ? 'rgba(245,158,11,0.6)' : 'rgba(255,255,255,0.1)'}; border-radius:8px; overflow:hidden; display:flex; flex-direction:column; box-shadow:0 4px 12px rgba(0,0,0,0.3)">
            <div style="position:relative; width:100%; aspect-ratio:1/1; overflow:hidden; background:#111; cursor:pointer" onclick="viewMomentsImageModal('${escapeHtml(c.image_url)}', '图${c.index} · ${escapeHtml(c.badge)} - ${escapeHtml(c.title)}')">
                <img src="${escapeHtml(c.image_url)}" style="width:100%; height:100%; object-fit:cover; display:block; transition:transform 0.3s ease" onmouseover="this.style.transform='scale(1.04)'" onmouseout="this.style.transform='scale(1.0)'"/>
                <div style="position:absolute; top:6px; left:6px; background:rgba(0,0,0,0.75); backdrop-filter:blur(4px); color:#fff; font-size:10px; font-weight:700; padding:2px 6px; border-radius:4px; border:1px solid rgba(255,255,255,0.2)">
                    图 ${c.index} · ${escapeHtml(c.badge)}
                </div>
                ${c.is_c_spot ? `<div style="position:absolute; top:6px; right:6px; background:linear-gradient(135deg,#f59e0b,#d97706); color:#000; font-size:10px; font-weight:800; padding:2px 6px; border-radius:4px; box-shadow:0 2px 6px rgba(0,0,0,0.4)">⭐ C位焦点</div>` : ''}
                ${c.stamp ? `<div style="position:absolute; bottom:6px; right:6px; background:rgba(220,38,38,0.85); color:#fff; font-size:9px; font-weight:800; padding:2px 5px; border-radius:3px; border:1px solid rgba(255,255,255,0.4)">💮 ${escapeHtml(c.stamp)}</div>` : ''}
            </div>
            <div style="padding:6px 8px; font-size:11px; background:rgba(0,0,0,0.25)">
                <div style="font-weight:700; color:#e2e8f0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap" title="${escapeHtml(c.title)}">${escapeHtml(c.title)}</div>
                <div style="font-size:10px; color:#38bdf8; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; margin-top:2px" title="${escapeHtml(c.matched_source || '')}">
                    ${c.source_type === 'video_frame' ? '🎥' : '🖼️'} ${escapeHtml(c.matched_source || '实勘素材')}
                </div>
            </div>
        </div>
    `).join('');

    // 素材匹配清单项目
    const matchItemsHtml = cards.map((c, i) => `
        <div style="display:flex; align-items:center; justify-content:space-between; gap:8px; padding:4px 8px; background:rgba(0,0,0,0.2); border-radius:6px; font-size:11px">
            <span style="color:#94a3b8; font-weight:600; white-space:nowrap">图 ${c.index} (${escapeHtml(c.badge)})</span>
            <span style="color:#38bdf8; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; text-align:right" title="${escapeHtml(c.matched_source || '')}">
                ${c.source_type === 'video_frame' ? '🎥 视频抽取' : '🖼️ 实拍原图'}: ${escapeHtml(c.matched_source || '图版')}
            </span>
        </div>
    `).join('');

    safeSetHTML(container, `
        <!-- 概览状态横幅 -->
        <div style="display:flex; justify-content:space-between; align-items:center; background:rgba(16,185,129,0.12); border:1px solid rgba(16,185,129,0.3); border-radius:8px; padding:10px 14px; flex-wrap:wrap; gap:8px">
            <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap">
                <span style="font-size:12px; font-weight:700; color:#86efac">当前切入流派:</span>
                <span style="font-size:12px; font-weight:600; color:#f8fafc; background:rgba(0,0,0,0.3); padding:3px 10px; border-radius:6px; border:1px solid rgba(255,255,255,0.15)">${escapeHtml(perspectiveName)}</span>
                <span style="font-size:11px; color:#f59e0b; background:rgba(245,158,11,0.15); border:1px solid rgba(245,158,11,0.3); border-radius:4px; padding:2px 8px; font-weight:700">💮 验真印章: [${escapeHtml(stampText)}]</span>
                <span style="font-size:11px; color:#38bdf8; background:rgba(56,189,248,0.12); border:1px solid rgba(56,189,248,0.28); border-radius:4px; padding:2px 8px; font-weight:600">📷 ${escapeHtml(matchedSummary)}</span>
                <span style="font-size:11px; color:var(--dim)">9张 1080x1080 纯正方形 1:1 发圈视觉规格</span>
            </div>
            <div style="display:flex; gap:8px; align-items:center">
                <button class="btn btn-secondary" onclick="viewMomentsImageModal('${escapeHtml(collageUrl)}', '朋友圈 3x3 连排效果预览大图')" style="padding:4px 10px; font-size:11px; font-weight:600; display:inline-flex; align-items:center; gap:4px">
                    🖼️ 查看 3x3 连排大图
                </button>
                <a href="${escapeHtml(zipUrl)}" download class="btn btn-primary" style="padding:4px 12px; font-size:11px; font-weight:600; text-decoration:none; display:inline-flex; align-items:center; gap:4px">
                    📦 一键打包下载 ZIP (9图+文案)
                </a>
            </div>
        </div>

        <!-- 核心内容两栏排版：左侧九宫格明细预览，右侧三个容器，左右容器底部对齐 -->
        <div style="display:grid; grid-template-columns: minmax(440px, 1.25fr) minmax(360px, 1fr); gap:16px; align-items:stretch">
            <!-- 左侧：九宫格 1~9 张独立卡片明细平铺预览 (高度 100% 撑满与右侧底部对齐) -->
            <div style="background:rgba(0,0,0,0.25); border:1px solid rgba(255,255,255,0.08); border-radius:10px; padding:14px; display:flex; flex-direction:column; height:100%">
                <div style="font-size:12px; font-weight:700; color:#f1f5f9; margin-bottom:12px; display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:6px">
                    <span style="display:inline-flex; align-items:center; gap:6px">
                        🧩 朋友圈九宫格卡片明细预览（图 1 ~ 图 9 · 点击可放大）:
                    </span>
                    <span style="font-size:10px; color:var(--dim)">第 5 张为 C 位核心焦点决策</span>
                </div>
                <div style="display:grid; grid-template-columns: repeat(3, 1fr); gap:10px; flex:1">
                    ${cardsHtml}
                </div>
            </div>

            <!-- 右侧：三个容器 (文案容器 + 9图匹配清单 + 发圈SOP)，文案容器弹性撑满使得左右底部严格对齐 -->
            <div style="display:flex; flex-direction:column; gap:12px; height:100%">
                <!-- 容器 1: 配套朋友圈高转化文案 (flex: 1 撑满剩余高度，让左右容器底部绝对对齐) -->
                <div style="background:rgba(0,0,0,0.25); border:1px solid rgba(255,255,255,0.08); border-radius:10px; padding:14px; display:flex; flex-direction:column; flex:1; min-height:220px">
                    <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:8px">
                        <span style="font-size:12px; font-weight:700; color:#86efac; display:inline-flex; align-items:center; gap:4px">
                            📝 配套朋友圈私域高转化文案:
                        </span>
                        <button class="btn btn-primary" onclick="copyMomentsCopywriting('${escapeHtml(profileId)}')" style="padding:4px 10px; font-size:11px; font-weight:600; display:inline-flex; align-items:center; gap:4px">
                            📋 一键复制文案
                        </button>
                    </div>
                    <textarea id="momentsCopywritingText" style="flex:1; width:100%; min-height:140px; padding:10px; background:rgba(0,0,0,0.4); border:1px solid rgba(255,255,255,0.15); border-radius:8px; color:#f8fafc; font-size:12px; line-height:1.65; resize:none; font-family:monospace">${escapeHtml(copywriting)}</textarea>
                    <div style="display:flex; justify-content:space-between; align-items:center; font-size:11px; color:var(--dim); margin-top:6px">
                        <span>字数统计: 约 ${copywriting.length} 字</span>
                        <span>${data.copy_source === 'ai' ? '✅ 已逐条核对：数字与说法均出自档案' : (data.copy_source === 'fallback' ? '📋 AI 稿未通过事实核对，已改用档案事实清单' : '内容均取自档案')}</span>
                    </div>
                </div>

                <!-- 容器 2: 9 图自动匹配素材清单 -->
                <div style="background:rgba(0,0,0,0.25); border:1px solid rgba(255,255,255,0.08); border-radius:10px; padding:12px; display:flex; flex-direction:column">
                    <div style="font-size:12px; font-weight:700; color:#38bdf8; margin-bottom:8px; display:flex; align-items:center; gap:5px">
                        <span>🎬 9 图自动匹配素材清单:</span>
                        <span style="font-size:10px; color:var(--dim)">（已从资产图库与实拍视频自动抽帧）</span>
                    </div>
                    <div style="display:grid; gap:4px; max-height:150px; overflow-y:auto">
                        ${matchItemsHtml}
                    </div>
                </div>

                <!-- 容器 3: 发圈 SOP -->
                <div style="background:rgba(0,0,0,0.2); border:1px dashed rgba(255,255,255,0.12); border-radius:10px; padding:12px">
                    <div style="font-size:11px; font-weight:700; color:#fbbf24; margin-bottom:4px">💡 朋友圈高成交发圈 SOP:</div>
                    <div style="font-size:11px; color:var(--dim); line-height:1.55">
                        1. 点击上方"<strong>一键打包下载 ZIP</strong>"，解压后获得 9 张顺序编排的高清卡片；<br/>
                        2. 微信朋友圈新建动态，按图 1 至图 9 顺序一次性选择 9 张图片上传（确保图 5 位于九宫格最正中心）；<br/>
                        3. 点击"<strong>一键复制文案</strong>"，粘贴至朋友圈正文发送；<br/>
                        4. 评论区首条跟进：贴出实勘视频链接或邀约私信发送完整《实勘排雷档案与规划红线白皮书》。
                    </div>
                </div>
            </div>
        </div>
    `);
}

function copyMomentsCopywriting(profileId = null) {
    const activeId = profileId || resourceCurrentProfileId;
    const textEl = document.getElementById('momentsCopywritingText');
    let text = textEl ? textEl.value : '';
    if (!text && activeId && window.__momentsCache && window.__momentsCache[activeId]) {
        text = window.__momentsCache[activeId].copywriting || '';
    }
    if (!text) {
        showToast('文案内容为空，请先制作九宫格', 'error');
        return;
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(() => {
            showToast('📋 朋友圈文案已复制到剪贴板，可直接发圈！', 'success');
        }).catch(err => {
            _fallbackCopy(text);
        });
    } else {
        _fallbackCopy(text);
    }
}

function _fallbackCopy(text) {
    try {
        const ta = document.createElement('textarea');
        ta.value = text;
        ta.style.position = 'fixed';
        ta.style.opacity = '0';
        document.body.appendChild(ta);
        ta.focus();
        ta.select();
        document.execCommand('copy');
        document.body.removeChild(ta);
        showToast('📋 朋友圈文案已复制到剪贴板！', 'success');
    } catch (e) {
        showToast('复制失败，请手动在文本框中全选复制', 'error');
    }
}

function downloadMomentsZip(profileId = null) {
    const activeId = profileId || resourceCurrentProfileId;
    const data = activeId && window.__momentsCache && window.__momentsCache[activeId];
    if (data && data.download_zip_url) {
        const a = document.createElement('a');
        a.href = data.download_zip_url;
        a.download = '';
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        showToast('📦 正在下载朋友圈九宫格高清图集与文案压缩包...', 'info');
    } else {
        showToast('尚未生成图集，请先点击"一键制作九宫格"', 'error');
    }
}

function viewMomentsImageModal(imgUrl, title) {
    if (!imgUrl) return;
    let modal = document.getElementById('momentsImageModal');
    if (!modal) {
        modal = document.createElement('div');
        modal.id = 'momentsImageModal';
        modal.style.position = 'fixed';
        modal.style.top = '0';
        modal.style.left = '0';
        modal.style.width = '100vw';
        modal.style.height = '100vh';
        modal.style.background = 'rgba(0,0,0,0.85)';
        modal.style.backdropFilter = 'blur(6px)';
        modal.style.zIndex = '99999';
        modal.style.display = 'flex';
        modal.style.flexDirection = 'column';
        modal.style.alignItems = 'center';
        modal.style.justifyContent = 'center';
        modal.style.padding = '20px';
        modal.onclick = (e) => {
            if (e.target === modal || e.target.classList.contains('close-btn')) {
                modal.style.display = 'none';
            }
        };
        document.body.appendChild(modal);
    }
    modal.innerHTML = `
        <div style="position:relative; max-width:90vw; max-height:90vh; display:flex; flex-direction:column; align-items:center; background:#18181b; border:1px solid rgba(255,255,255,0.2); border-radius:12px; padding:16px; box-shadow:0 12px 36px rgba(0,0,0,0.6)">
            <div style="display:flex; justify-content:space-between; align-items:center; width:100%; margin-bottom:12px">
                <span style="font-size:14px; font-weight:700; color:#86efac">${escapeHtml(title || '朋友圈卡片高清预览')}</span>
                <button class="close-btn" style="background:none; border:none; color:#e2e8f0; font-size:20px; cursor:pointer; padding:4px 8px; border-radius:4px" onclick="document.getElementById('momentsImageModal').style.display='none'">✕</button>
            </div>
            <div style="flex:1; display:flex; align-items:center; justify-content:center; overflow:hidden">
                <img src="${escapeHtml(imgUrl)}" style="max-width:100%; max-height:78vh; object-fit:contain; border-radius:6px; box-shadow:0 6px 18px rgba(0,0,0,0.4)"/>
            </div>
            <div style="margin-top:10px; font-size:11px; color:var(--dim)">
                提示：可在此处右键另存图片，或按 Esc / 点击空白处关闭
            </div>
        </div>
    `;
    modal.style.display = 'flex';
}

