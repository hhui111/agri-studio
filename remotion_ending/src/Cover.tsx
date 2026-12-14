import React from 'react';
import {
  AbsoluteFill,
  Img,
  interpolate,
  useCurrentFrame,
  staticFile,
} from 'remotion';

export type CoverProps = {
  badge: string;
  videoTitle: string;      // v10.6 视频主标题（y=660 上方左侧钩子大字）
  fixedTitle: string;      // 主标题（大字招牌）
  number: string;          // 编号
  subtitle: string;        // 地点/副标题
  // 颜色主题（招商海报风：米黄底/大红字/金印章）
  themeMain: string;       // 主色（底色/主背景）
  themeAccent: string;     // 强调色（大标题）
  themeHighlight: string;  // 高亮色（印章/装饰）
  // 字号
  fixedTitleSize: number;
  numberSize: number;
  subtitleSize: number;
  badgeSize: number;
  // 高级自定义样式
  badgeColor?: string;
  badgeBg?: string;
  badgeBold?: boolean;
  cardBg?: string;
  cardBorder?: string;
  titleColor?: string;
  titleBold?: boolean;
  fixedTitleColor?: string;
  fixedTitleBold?: boolean;
  numberColor?: string;
  numberBold?: boolean;
  subtitleColor?: string;
  subtitleBold?: boolean;
  // 背景
  bgPath?: string;         // 可选背景图（Remotion public/ 内相对路径）
  bgEnabled: boolean;
  // Logo
  logoPath?: string;
  logoEnabled: boolean;
  // v10.5 双平台合规
  showSafeGuide: boolean;  // 显示抖音+视频号安全区辅助线（调试用）
};

// 双平台安全区（1080×1920 画布）
// - 抖音: 中心 720×1280 永久可见；底部 ~400px 被 UI 遮挡；右侧 ~200px 是互动栏
// - 视频号: 3:4 关键区 (1080×1440) 全屏可见；底部 ~320px 遮挡
// 取交集: y ∈ [280, 1400] 是"绝对安全"；x ∈ [80, 880] 避开左右 UI
export const SAFE = {
  topGuard: 280,      // 上方禁区
  bottomGuard: 520,   // 下方禁区（1920 - 520 = 1400 为安全下边）
  leftGuard: 80,      // 左侧禁区（视频号头像/关注按钮）
  rightGuard: 200,    // 右侧禁区（抖音互动栏：心、评论、分享）
  safeTop: 280,
  safeBottom: 1400,
  safeLeft: 80,
  safeRight: 880,
};

export const DEFAULT_COVER_PROPS: CoverProps = {
  badge: '芋灵辉·农业招商',
  videoTitle: '急招租·手续齐全',
  fixedTitle: '30亩苗圃基地出租/转让',
  number: '编号：YLHSS2026070301',
  subtitle: '成都 · 双流',
  themeMain: '#faecc4',      // 米黄（宣纸质感）
  themeAccent: '#c62828',    // 中国红（大标题）
  themeHighlight: '#b8860b', // 古铜金（印章 & 装饰）
  fixedTitleSize: 128,
  numberSize: 36,
  subtitleSize: 60,
  badgeSize: 42,
  bgPath: undefined,
  bgEnabled: false,
  logoPath: undefined,
  logoEnabled: false,
  showSafeGuide: false,
};

/**
 * 招商海报风封面（辉哥定制 · v2 · Vision AI 优化版）
 * 目标受众：40-60岁男性老板/农户 · 抖音 76-90% 男性 / 视频号 75-93% 男性
 * 心理：需要直接、可信、看得懂；怕虚假、怕吃亏；信"人"不信"设计"。
 * v2 优化：
 *   - 主标题智能拆解：数字+规模("30亩") 高亮为金底红字奖牌，动作词("出租/转让") 独立红底反白强化
 *   - 印章换中文可读，加轻微歪斜+做旧感
 *   - 主标题下方加"大白话卖点带"（老板亲发/路好车通/水电齐全）
 */

// 智能拆主标题：拿出"XX亩"数字块 + 动作词（出租/转让/招租/转让/招商）
function splitTitle(title: string): { prefix: string; scale: string; middle: string; action: string; suffix: string } {
  const s = title.trim();
  // 数字+亩
  const scaleMatch = s.match(/(\d+\s*[亩畝亩])/);
  const scale = scaleMatch ? scaleMatch[1] : '';
  // 动作词（v10.5.5：支持"出租/转让"这类组合词，整体作为一个 action）
  const actionAtom = '出租|转让|招租|招商|转租|承包|转包';
  const actionRegex = new RegExp(`((?:${actionAtom})(?:\\s*[/／・·、]\\s*(?:${actionAtom}))*)`);
  const actionMatch = s.match(actionRegex);
  const action = actionMatch ? actionMatch[1] : '';

  if (!scale && !action) {
    return { prefix: s, scale: '', middle: '', action: '', suffix: '' };
  }
  if (scale && action) {
    const [_, rest1] = s.split(scale);
    const [middlePart, suffix] = (rest1 || '').split(action);
    return {
      prefix: '',
      scale,
      middle: (middlePart || '').replace(/^[·・\s\/、]+|[·・\s\/、]+$/g, ''),
      action,
      suffix: (suffix || '').replace(/^[·・\s\/、]+/, ''),
    };
  }
  if (scale) {
    const [prefix, suffix] = s.split(scale);
    return { prefix, scale, middle: '', action: '', suffix };
  }
  // 只有动作
  const [prefix, suffix] = s.split(action);
  return { prefix, scale: '', middle: '', action, suffix };
}

export const Cover: React.FC<CoverProps> = (props) => {
  const frame = useCurrentFrame();

  // v10.36【辉哥铁律：首帧完全定格完整海报】
  // 规则：前 24 帧（约 0.8 秒）强制 100% 完整显示海报所有要素（包括标题、出租、印章、卖点卡片、金色边框），
  // 绝不发生第 1 帧透明度突然归零重弹。
  // 在完整展示期结束后，启动动效（微呼吸/印章盖印放大），动画完成后平滑切入主视频实勘。
  const HOLD_FRAMES = 24; // 前 0.8 秒完全静止展开
  const isHolding = frame < HOLD_FRAMES;
  const animFrame = Math.max(frame - HOLD_FRAMES, 0);

  const stampScale = isHolding ? 1 : interpolate(animFrame, [0, 22], [1, 1.05], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const stampRot = isHolding ? -8 : interpolate(animFrame, [0, 22], [-8, -6], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const titleOpacity = 1; // 标题自始至终 100% 完整可见，杜绝闪烁消失
  const titleY = isHolding ? 0 : interpolate(animFrame, [0, 20], [0, -6], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const secOpacity = 1; // 卖点与副标自始至终 100% 完整可见
  const secY = isHolding ? 0 : interpolate(animFrame, [0, 20], [0, -4], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const barWidth = 100; // 金色细边与红条从第 0 帧起就是 100% 完整形态，绝不从 0 抽拉

  // 主标题轻微呼吸放大（招商海报风克制版，不要太抖）
  const titleBreath = interpolate(
    frame % 90,
    [0, 45, 90],
    [1, 1.015, 1],
    { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' },
  );

  // 印章持续微微呼吸（模拟盖章后的存在感）
  const stampBreath = interpolate(
    frame % 60,
    [0, 30, 60],
    [1, 1.03, 1],
    { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' },
  );

  const hasBg = props.bgEnabled && props.bgPath;
  const hasLogo = props.logoEnabled && props.logoPath;

  // 米黄底纹（模拟宣纸/牛皮纸）
  const paperTexture: React.CSSProperties = {
    background: `
      radial-gradient(ellipse at top left, rgba(0,0,0,0.06), transparent 50%),
      radial-gradient(ellipse at bottom right, rgba(0,0,0,0.06), transparent 50%),
      linear-gradient(160deg, ${props.themeMain} 0%, #f7dfae 100%)
    `,
  };

  return (
    <AbsoluteFill
      style={{
        ...(hasBg ? { background: '#000' } : paperTexture),
        fontFamily:
          '"PingFang SC","Hiragino Sans GB","Microsoft YaHei","Songti SC","STSong","Noto Sans CJK SC",serif',
        overflow: 'hidden',
      }}
    >
      {/* 背景图 + 米黄叠加保持基调 */}
      {hasBg && (
        <>
          <Img
            src={staticFile(props.bgPath as string)}
            style={{
              position: 'absolute', inset: 0, width: '100%', height: '100%',
              objectFit: 'cover',
            }}
          />
          <div
            style={{
              position: 'absolute', inset: 0,
              background: `
                linear-gradient(180deg,
                  ${props.themeMain}ee 0%,
                  ${props.themeMain}88 15%,
                  transparent 35%,
                  transparent 65%,
                  ${props.themeMain}88 85%,
                  ${props.themeMain}ee 100%)
              `,
            }}
          />
        </>
      )}

      {/* 顶部粗红条（v10.5 移入安全区上边 y=280） + 底部粗红条（v10.5 移入安全区下边 y=1400） */}
      <div style={{ position: 'absolute', top: SAFE.safeTop, left: 0, width: `${barWidth}%`, height: 24, background: props.themeAccent }} />
      <div style={{ position: 'absolute', top: SAFE.safeBottom - 24, right: 0, width: `${barWidth}%`, height: 24, background: props.themeAccent }} />

      {/* 内圈金色细边（v10.5.3 视觉左右居中：用 x 交集 [200, 880] 作对称边界，宽度=680，两侧各留 200） */}
      <div style={{
        position: 'absolute',
        top: SAFE.safeTop + 24, left: 200, right: 200,
        bottom: 1920 - SAFE.safeBottom + 24,
        border: `3px solid ${props.cardBorder || props.themeHighlight}`,
        pointerEvents: 'none',
      }} />
      <div style={{
        position: 'absolute',
        top: SAFE.safeTop + 40, left: 216, right: 216,
        bottom: 1920 - SAFE.safeBottom + 40,
        border: `1px solid ${props.cardBorder || props.themeHighlight}88`,
        pointerEvents: 'none',
      }} />

      {/* 顶部横幅：招商信息（v10.5 top=340 在安全区内） */}
      <div style={{
        position: 'absolute', top: 340, left: 0, width: '100%',
        textAlign: 'center',
      }}>
        <span style={{
          display: 'inline-block',
          padding: '18px 60px',
          fontSize: props.badgeSize,
          color: props.badgeColor || '#fff',
          fontWeight: props.badgeBold === false ? 700 : 900,
          letterSpacing: 10,
          background: props.badgeBg || props.themeAccent,
          borderTop: `3px solid ${props.cardBorder || props.themeHighlight}`,
          borderBottom: `3px solid ${props.cardBorder || props.themeHighlight}`,
          boxShadow: '0 6px 24px rgba(0,0,0,0.25)',
        }}>
          {props.badge}
        </span>
      </div>

      {/* 主标题（v2：智能拆解 · 数字奖牌 + 动作反白 + 普通字） */}
      {(() => {
        const parts = splitTitle(props.fixedTitle);
        // v10.6.7：辉哥极严排版规范 —— 严防文字撑满色块/贴边
        // 标杆基准：v01 为 4 个字（“25亩土地”），留白充足。
        // 若出现 6-7 个字（如“25亩一级肥地”），字号过大导致贴到黄色底块边缘，视觉上“撑破/撑出来”。
        // 约束：主文字宽度绝不能超过黄色色块内部安全版心；字号根据字符数严格递减，保证左右至少拥有充足呼吸留白
        const fullMainText = [parts.prefix, parts.scale, parts.middle].filter(Boolean).join('');
        const maxTextLen = Math.max(fullMainText.length, (parts.action || '').length, 1);
        let unifiedSize = Math.round(props.fixedTitleSize * 1.05);
        if (maxTextLen > 4) {
          // 4字以上阶梯收紧字号：4字=54px, 5字=46px, 6字=40px, 7字=34px
          unifiedSize = Math.min(unifiedSize, Math.floor(250 / (maxTextLen * 0.95)));
        }
        unifiedSize = Math.max(30, Math.min(unifiedSize, 54));
        const normalSize = unifiedSize;
        const actionSize = Math.min(unifiedSize, 48);

        return (
          <div
            style={{
              position: 'absolute',
              top: 730,
              left: 200,
              right: 200,
              textAlign: 'center',
              boxSizing: 'border-box',
              opacity: titleOpacity,
              transform: `translateY(${titleY}px) scale(${titleBreath})`,
              transformOrigin: 'center',
              display: 'flex',
              flexDirection: 'column',
              alignItems: 'center',
              gap: 24,
            }}
          >
            {/* 第一行：规模+中间描述（统一下调 padding 防止撑出版心竖线） */}
            {(parts.scale || parts.middle || parts.prefix) ? (
              <span style={{
                display: 'inline-block',
                padding: '12px 42px',
                fontSize: normalSize,
                color: props.fixedTitleColor || '#fff',
                fontWeight: props.fixedTitleBold === false ? 700 : 900,
                letterSpacing: 4,
                background: `linear-gradient(135deg, ${props.themeHighlight}, #d4a24c)`,
                borderRadius: 8,
                boxShadow: `0 8px 24px rgba(198,40,40,0.5)`,
                textShadow: `0 2px 4px rgba(0,0,0,0.3)`,
                whiteSpace: 'nowrap',
                lineHeight: 1,
                maxWidth: '100%',
                boxSizing: 'border-box',
              }}>
                {fullMainText}
              </span>
            ) : null}
            {/* 第二行：动作词 */}
            {parts.action ? (
              <span style={{
                display: 'inline-block',
                padding: '12px 42px',
                fontSize: actionSize,
                color: '#fff',
                fontWeight: 900,
                letterSpacing: 4,
                background: props.themeAccent,
                borderRadius: 8,
                boxShadow: `0 8px 24px rgba(198,40,40,0.5)`,
                textShadow: `0 2px 4px rgba(0,0,0,0.3)`,
                whiteSpace: 'nowrap',
                lineHeight: 1,
                maxWidth: '100%',
                boxSizing: 'border-box',
              }}>{parts.action}</span>
            ) : null}
            {parts.suffix ? (
              <span style={{
                fontSize: normalSize,
                color: props.themeAccent,
                fontWeight: 900,
                letterSpacing: 4,
              }}>{parts.suffix}</span>
            ) : null}
          </div>
        );
      })()}

      {/* v2 卖点带：大白话（v10.5 移到 y=1140，仍在安全区） */}
      <div style={{
        position: 'absolute',
        top: 1140,
        left: 0,
        width: '100%',
        textAlign: 'center',
        opacity: secOpacity,
      }}>
        <div style={{
          display: 'inline-flex',
          alignItems: 'center',
          gap: 16,
          padding: '10px 32px',
          background: '#2d4a2d',
          border: `2px solid #d4a24c`,
          borderRadius: 999,
          fontSize: 38,
          color: '#faecc4',
          fontWeight: 800,
          letterSpacing: 4,
          boxShadow: '0 4px 12px rgba(0,0,0,0.2)',
        }}>
          <span>交通水源方便</span>
          <span style={{ opacity: 0.5 }}>·</span>
          <span>看地随时来</span>
        </div>
      </div>

      {/* 封面视频标题（v10.6.2：两行样式统一 + 收缩字号进入金框范围 x=[200,880] 宽=680） */}
      {props.videoTitle ? (
        <div
          style={{
            position: 'absolute',
            top: 490,
            left: 200,
            right: 200,
            textAlign: 'center',
            opacity: secOpacity,
            transform: `translateY(${(1 - secOpacity) * 20}px)`,
          }}
        >
          {(() => {
            // 智能两行分割：优先用换行符/顿号/斜杠/中点/空格断行
            const raw = String(props.videoTitle || '').trim();
            let line1 = raw, line2 = '';
            const nlMatch = raw.match(/[\n\r]/);
            if (nlMatch) {
              const idx = nlMatch.index!;
              line1 = raw.slice(0, idx).trim();
              line2 = raw.slice(idx + 1).trim();
            } else if (raw.length > 13) {
              const seps = ['·', '・', '、', '/', '／', ' ', '，', ',', '。', '！', '!'];
              const mid = Math.floor(raw.length / 2);
              let bestIdx = -1, bestDist = Infinity;
              // 铁律：每行至少保留 4 个字，杜绝孤字成行
              for (let i = 4; i <= raw.length - 4; i++) {
                if (seps.includes(raw[i])) {
                  const d = Math.abs(i - mid);
                  if (d < bestDist) { bestDist = d; bestIdx = i; }
                }
              }
              if (bestIdx >= 4 && (raw.length - bestIdx - 1) >= 4) {
                line1 = raw.slice(0, bestIdx).trim();
                line2 = raw.slice(bestIdx + 1).trim();
              } else {
                line1 = raw.slice(0, mid);
                line2 = raw.slice(mid);
              }
            }
            // 自适应字号：金框内宽 680 - 安全内距 80 = 600 可用
            const maxLen = Math.max(line1.length, line2.length, 1);
            let fontSize = Math.floor(520 / maxLen);
            fontSize = Math.max(28, Math.min(fontSize, 46));

            // v10.6.6：统一父级规整容器，彻底消除左右阶梯状凸出与非对称形变
            return (
              <div style={{
                display: 'inline-flex',
                flexDirection: 'column',
                alignItems: 'center',
                background: '#c62828',
                borderRadius: 12,
                boxShadow: '0 6px 18px rgba(0,0,0,0.28), 3px 3px 0 rgba(184,134,11,0.85)',
                padding: line2 ? '10px 28px' : '10px 36px',
                maxWidth: '100%',
                boxSizing: 'border-box',
              }}>
                <div style={{
                  color: props.titleColor || '#ffe066',
                  fontSize,
                  fontWeight: props.titleBold === false ? 700 : 900,
                  letterSpacing: 4,
                  lineHeight: 1.25,
                  textShadow: '0 2px 4px rgba(0,0,0,0.45)',
                  fontFamily: '"Songti SC","STSong","PingFang SC",serif',
                  whiteSpace: 'nowrap',
                  textAlign: 'center',
                }}>{line1}</div>
                {line2 ? (
                  <div style={{
                    color: props.titleColor || '#ffe066',
                    fontSize,
                    fontWeight: props.titleBold === false ? 700 : 900,
                    letterSpacing: 4,
                    lineHeight: 1.25,
                    textShadow: '0 2px 4px rgba(0,0,0,0.45)',
                    fontFamily: '"Songti SC","STSong","PingFang SC",serif',
                    whiteSpace: 'nowrap',
                    textAlign: 'center',
                    marginTop: 4,
                  }}>{line2}</div>
                ) : null}
              </div>
            );
          })()}
        </div>
      ) : null}

      {/* 编号（v10.6.3：从右上角移到"出租/转让"下方居中 y=1070，压在卖点带上方） */}
      {props.number ? (
        <div
          style={{
            position: 'absolute',
            top: 1070,
            left: 0,
            width: '100%',
            textAlign: 'center',
            fontSize: 26,
            color: props.numberColor || '#5c4020',
            opacity: secOpacity * 0.85,
            letterSpacing: 2,
            fontWeight: props.numberBold === false ? 500 : 700,
          }}
        >
          <span style={{
            display: 'inline-block',
            padding: '4px 18px',
            background: 'rgba(250, 236, 196, 0.7)',
            borderRadius: 6,
            borderBottom: '2px solid rgba(184, 134, 11, 0.6)',
          }}>{props.number}</span>
        </div>
      ) : null}

      {/* 副标题（真源驱动：短地点如“成都 · 青白江”带雅致金线；长标语自适应，严禁穿模） */}
      <div
        style={{
          position: 'absolute',
          top: 1260,
          left: 0,
          width: '100%',
          textAlign: 'center',
          opacity: secOpacity,
          transform: `translateY(${-secY}px)`,
        }}
      >
        <div style={{
          display: 'inline-flex', alignItems: 'center', justifyContent: 'center', gap: props.subtitle.length > 8 ? 12 : 24,
        }}>
          {props.subtitle.length <= 8 && (
            <span style={{ width: 60, height: 3, background: props.themeAccent, flexShrink: 0 }} />
          )}
          <span style={{
            fontSize: props.subtitle.length > 8 ? 34 : 64,
            color: props.subtitleColor || props.themeAccent,
            fontWeight: props.subtitleBold === false ? 700 : 900,
            letterSpacing: props.subtitle.length > 8 ? 2 : 8,
            textShadow: `2px 2px 0 ${props.themeHighlight}66`,
            whiteSpace: 'nowrap',
          }}>
            {props.subtitle}
          </span>
          {props.subtitle.length <= 8 && (
            <span style={{ width: 60, height: 3, background: props.themeAccent, flexShrink: 0 }} />
          )}
        </div>
      </div>

      {/* v10.5：底部横幅原在 y=1740 会被抖音/视频号 UI 完全遮挡，已移除。CTA 已并入卖点带内。 */}

      {/* 右上角 Logo 品牌章（v10.5.11：左下微调进入金框内 top 300→360, right 200→240） */}
      {hasLogo && (
        <div
          style={{
            position: 'absolute',
            top: 360,
            right: 240,
            width: 120,
            height: 120,
            transform: `rotate(${stampRot}deg) scale(${stampScale * stampBreath})`,
            transformOrigin: 'center',
          }}
        >
          <div style={{
            width: '100%', height: '100%',
            borderRadius: '50%',
            background: 'transparent',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            overflow: 'hidden',
          }}>
            <Img
              src={staticFile(props.logoPath as string)}
              style={{ width: '100%', height: '100%', objectFit: 'contain' }}
            />
          </div>
        </div>
      )}
      {/* v10.5 安全区可视化（调试开关 showSafeGuide=true 时显示） */}
      {props.showSafeGuide && (
        <>
          {/* 顶部禁区 */}
          <div style={{ position: 'absolute', top: 0, left: 0, right: 0, height: SAFE.topGuard, background: 'rgba(255,0,0,0.15)', border: '2px dashed #ff3333', pointerEvents: 'none' }}>
            <span style={{ position: 'absolute', top: 20, left: 20, color: '#fff', background: '#c00', padding: '4px 10px', fontSize: 22, fontWeight: 700 }}>顶部禁区（下拉/UI）</span>
          </div>
          {/* 底部禁区（1400-1920） */}
          <div style={{ position: 'absolute', top: SAFE.safeBottom, left: 0, right: 0, bottom: 0, background: 'rgba(255,0,0,0.18)', border: '2px dashed #ff3333', pointerEvents: 'none' }}>
            <span style={{ position: 'absolute', top: 20, left: 20, color: '#fff', background: '#c00', padding: '4px 10px', fontSize: 22, fontWeight: 700 }}>底部禁区（抖音进度条/视频号互动）</span>
          </div>
          {/* 右侧禁区 */}
          <div style={{ position: 'absolute', top: SAFE.safeTop, right: 0, width: SAFE.rightGuard, bottom: 1920 - SAFE.safeBottom, background: 'rgba(255,200,0,0.15)', border: '2px dashed #f5a', pointerEvents: 'none' }}>
            <span style={{ position: 'absolute', top: '50%', right: 10, transform: 'rotate(90deg) translateY(-50%)', color: '#fff', background: '#c60', padding: '2px 8px', fontSize: 18, fontWeight: 700 }}>抖音右栏</span>
          </div>
          {/* 左侧禁区 */}
          <div style={{ position: 'absolute', top: SAFE.safeTop, left: 0, width: SAFE.leftGuard, bottom: 1920 - SAFE.safeBottom, background: 'rgba(255,200,0,0.15)', border: '2px dashed #f5a', pointerEvents: 'none' }}>
            <span style={{ position: 'absolute', top: '50%', left: 10, transform: 'rotate(-90deg) translateY(-50%)', color: '#fff', background: '#c60', padding: '2px 8px', fontSize: 18, fontWeight: 700 }}>视频号左栏</span>
          </div>
          {/* 3:4 关键区框 */}
          <div style={{ position: 'absolute', top: 240, left: 0, right: 0, height: 1440, border: '3px dashed #00ff88', pointerEvents: 'none' }}>
            <span style={{ position: 'absolute', top: 10, left: '50%', transform: 'translateX(-50%)', color: '#000', background: '#0f8', padding: '4px 10px', fontSize: 20, fontWeight: 700 }}>视频号 3:4 关键区</span>
          </div>
        </>
      )}
    </AbsoluteFill>
  );
};
