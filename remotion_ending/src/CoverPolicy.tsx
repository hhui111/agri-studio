import React from 'react';
import {
  AbsoluteFill,
  Img,
  interpolate,
  useCurrentFrame,
  staticFile,
} from 'remotion';
import { SAFE } from './Cover';
import { smartWrapTitle } from './titleWrap';

/**
 * 农业政策解读 / 干货分享封面
 * 目标受众：40-60 岁老板 + 农户 · 看权威 · 要读得懂
 * 视觉基调：深蓝专业 + 金色章印 + 白字知识感（区别于招商海报的米黄大红）
 * v10.7 定制版
 */

export type CoverPolicyProps = {
  categoryTag: string;      // 顶部胶囊 "📢 最新政策" / "💡 干货速览" / "🎯 补贴解读"
  mainTitle: string;         // 主标题（两行紧贴 · 政策一句话）
  keyPoint: string;          // 核心结论一句话（下方橙红章印）
  bullet1: string;           // 政策要点 1
  bullet2: string;           // 政策要点 2
  bullet3: string;           // 政策要点 3
  sourceText: string;        // 来源标识 "来源：农业农村部 · 2026 年 X 号文"
  issueNo: string;           // 期号 "第 087 期 · 2026-07"
  // 主题色
  themeMain: string;         // 深蓝底（#0d2b4e）
  themeAccent: string;       // 金/橙强调（#d4a24c）
  themeHighlight: string;    // 高亮章印色（#c62828）
  // 背景 + logo
  bgPath?: string;
  bgEnabled: boolean;
  logoPath?: string;
  logoEnabled: boolean;
  // 调试
  showSafeGuide: boolean;
};

export const DEFAULT_COVER_POLICY_PROPS: CoverPolicyProps = {
  categoryTag: '📢 强农惠农 · 政策速览',
  mainTitle: '三农政策红利与申报指南·行家权威拆解',
  keyPoint: '研判申报条件·明晰扶持边界',
  bullet1: '① 申报主体：家庭农场 · 农民合作社 · 种养大户',
  bullet2: '② 扶持标准：依属地最新正式文件核准执行',
  bullet3: '③ 办理方式：向乡镇农业综合服务中心咨询备案',
  sourceText: '来源：芋灵辉三农政策研究中心',
  issueNo: '强农惠农政策解读专刊',
  themeMain: '#0d2b4e',
  themeAccent: '#d4a24c',
  themeHighlight: '#c62828',
  bgPath: undefined,
  bgEnabled: false,
  logoPath: undefined,
  logoEnabled: false,
  showSafeGuide: false,
};

export const CoverPolicy: React.FC<CoverPolicyProps> = (props) => {
  const frame = useCurrentFrame();

  // v10.36【辉哥铁律：首帧完全定格完整海报】
  // 规则：前 24 帧（约 0.8 秒）强制 100% 完整显示海报所有要素，绝不发生第 1 帧透明度突然归零重弹。
  const HOLD_FRAMES = 24;
  const isHolding = frame < HOLD_FRAMES;
  const animFrame = Math.max(frame - HOLD_FRAMES, 0);

  const stampScale = isHolding ? 1 : interpolate(animFrame, [0, 24], [1, 1.05], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const tagOpacity = 1;
  const tagY = isHolding ? 0 : interpolate(animFrame, [0, 18], [0, -4], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const titleOpacity = 1;
  const titleY = isHolding ? 0 : interpolate(animFrame, [0, 22], [0, -6], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const secOpacity = 1;
  const bulletOpacity = 1;
  const bulletY = isHolding ? 0 : interpolate(animFrame, [0, 24], [0, -4], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const barWidth = 100;
  const stampRot = isHolding ? -5 : interpolate(animFrame, [0, 24], [-5, -4], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const stampBreath = interpolate(frame % 90, [0, 45, 90], [1, 1.02, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });

  const hasBg = props.bgEnabled && props.bgPath;
  const hasLogo = props.logoEnabled && props.logoPath;

  const wrappedTitle = smartWrapTitle(props.mainTitle);
  const titleLines = wrappedTitle.lines;
  const longestChars = Math.max(1, ...titleLines.map((line) => Array.from(line).length));
  // 实际可用宽 552px：总宽 640 - 左右 padding 88；同时扣除字间距和数字放大。
  let titleSize = Math.floor((530 - Math.max(0, longestChars - 1) * 4) / Math.max(wrappedTitle.maxVisualUnits, 1));
  titleSize = Math.max(38, Math.min(titleSize, 66));

  const bullets = [props.bullet1, props.bullet2, props.bullet3].filter(Boolean);

  return (
    <AbsoluteFill
      style={{
        // v10.9.3 三段式沙漏渐变：上下深黑蓝→中间亮蓝（视觉突出主内容区）
        background: `
          radial-gradient(ellipse at top left, rgba(0,0,0,0.22), transparent 55%),
          radial-gradient(ellipse at bottom right, rgba(0,0,0,0.22), transparent 55%),
          linear-gradient(180deg,
            #020814 0%,
            #061a30 12%,
            #0d3868 42%,
            #1a4d80 50%,
            #0d3868 58%,
            #061a30 88%,
            #020814 100%)
        `,
        fontFamily: '"PingFang SC","Songti SC","STSong",sans-serif',
      }}
    >
      {/* 背景图 + 深蓝三段式叠加（v10.9.2：与无背景图版本视觉一致） */}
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
              background: `linear-gradient(180deg,
                rgba(3,13,28,0.96) 0%,
                rgba(6,26,48,0.85) 15%,
                rgba(13,43,78,0.55) 45%,
                rgba(13,43,78,0.55) 55%,
                rgba(6,26,48,0.85) 85%,
                rgba(3,13,28,0.96) 100%)`,
            }}
          />
        </>
      )}

      {/* 顶部/底部金条（安全区边界） */}
      <div style={{ position: 'absolute', top: SAFE.safeTop, left: 0, width: `${barWidth}%`, height: 6, background: props.themeAccent }} />
      <div style={{ position: 'absolute', top: SAFE.safeBottom - 6, right: 0, width: `${barWidth}%`, height: 6, background: props.themeAccent }} />

      {/* 内圈金细边（左右对称落在金框范围内） */}
      <div style={{
        position: 'absolute',
        top: SAFE.safeTop + 24, left: 200, right: 200,
        bottom: 1920 - SAFE.safeBottom + 24,
        border: `2px solid ${props.themeAccent}88`,
        pointerEvents: 'none',
      }} />

      {/* 顶部品牌横幅 (v10.8.1：整体上移，紧贴 Logo 底 420，top=450) */}
      <div style={{
        position: 'absolute', top: 450, left: 220, right: 220, textAlign: 'center',
        opacity: tagOpacity, transform: `translateY(${tagY}px)`,
      }}>
        <span style={{
          display: 'inline-block',
          padding: '18px 46px',
          background: `linear-gradient(135deg, ${props.themeAccent}, #f5c96a)`,
          color: props.themeMain,
          fontSize: 44,
          fontWeight: 900,
          letterSpacing: 4,
          borderRadius: 36,
          boxShadow: `0 8px 26px rgba(212,162,76,0.6), inset 0 -3px 0 rgba(0,0,0,0.15)`,
          border: `3px solid #fff`,
        }}>
          {props.categoryTag}
        </span>
      </div>

      {/* 右上角 Logo 品牌章（v10.7.8：收进抖音/视频号双平台安全区 top:300 right:200 width:120
          → 右边界 = 1080-200 = 880 = safeRight，顶部 300 > safeTop=280，完全脱离右侧互动栏 & 顶部关注区） */}
      {hasLogo && (
        <div
          style={{
            position: 'absolute',
            top: 300,
            right: 200,
            width: 120,
            height: 120,
            transform: `rotate(${stampRot}deg) scale(${stampScale * stampBreath})`,
            transformOrigin: 'center',
            background: 'transparent',
            padding: 4,
          }}
        >
          <div style={{
            width: '100%', height: '100%', borderRadius: '50%',
            border: `4px solid ${props.themeAccent}`,
            boxShadow: `0 0 0 3px #fff, 0 0 24px rgba(212,162,76,0.55)`,
            overflow: 'hidden',
          }}>
            <Img
              src={staticFile(props.logoPath as string)}
              style={{ width: '100%', height: '100%', objectFit: 'contain' }}
            />
          </div>
        </div>
      )}

      {/* 主标题 —— 两行紧贴一体（v10.8.6：辉哥指令 top=660） */}
      <div style={{
        position: 'absolute',
        top: 660,
        left: 220,
        right: 220,
        textAlign: 'center',
        opacity: titleOpacity,
        transform: `translateY(${titleY}px)`,
      }}>
        {(() => {
          const lineStyleBase: React.CSSProperties = {
            display: 'inline-block',
            padding: '22px 44px',
            background: 'linear-gradient(135deg, #ffffff 0%, #f4e9c9 100%)',
            color: props.themeMain,
            fontSize: titleSize + 6,
            fontWeight: 900,
            letterSpacing: 4,
            lineHeight: 1.15,
            boxShadow: '0 12px 30px rgba(0,0,0,0.4), 5px 5px 0 rgba(212,162,76,0.9)',
            textShadow: '0 1px 2px rgba(0,0,0,0.12)',
            fontFamily: '"PingFang SC","Songti SC","STSong",sans-serif',
            maxWidth: '100%',
            width: '100%',
            boxSizing: 'border-box',
            border: `3px solid ${props.themeAccent}`,
            whiteSpace: 'nowrap',
          };
          // v10.7.3 关键数字高亮：数字/百分号/亩/万/元 自动变红
          const renderHighlighted = (text: string) => {
            const parts = text.split(/(\d+(?:\.\d+)?[亩万元%]?|\d{4}[-年])/g);
            return parts.map((p, i) => {
              if (/\d/.test(p)) {
                return <span key={i} style={{
                  color: props.themeHighlight,
                  fontSize: '1.15em',
                  fontWeight: 900,
                  textShadow: '0 2px 4px rgba(198,40,40,0.3)',
                }}>{p}</span>;
              }
              return <span key={i}>{p}</span>;
            });
          };
          return <>{titleLines.map((line, index) => {
            const first = index === 0;
            const last = index === titleLines.length - 1;
            return <div key={`${index}-${line}`} style={{marginTop: first ? 0 : -3}}><div style={{
              ...lineStyleBase,
              borderRadius: titleLines.length === 1 ? 16 : first ? '16px 16px 0 0' : last ? '0 0 16px 16px' : 0,
              paddingTop: first ? 22 : 8,
              paddingBottom: last ? 22 : 8,
              borderTop: first ? `3px solid ${props.themeAccent}` : 'none',
              borderBottom: last ? `3px solid ${props.themeAccent}` : 'none',
            }}>{renderHighlighted(line)}</div></div>;
          })}</>;
        })()}
      </div>

      {/* 核心结论章印（v10.8.4：继续下移 40，y=1100，与主标题保持约 150px 视觉间距） */}
      {props.keyPoint ? (
        <div style={{
          position: 'absolute',
          top: 1100,
          left: 0,
          width: '100%',
          textAlign: 'center',
          opacity: secOpacity,
          pointerEvents: 'none',
        }}>
          <div style={{
            display: 'inline-block',
            transform: `rotate(-8deg)`,
            transformOrigin: 'center center',
          }}>
            <span style={{
              display: 'inline-block',
              padding: '14px 44px',
              background: `linear-gradient(135deg, ${props.themeHighlight}, #a01818)`,
              color: '#ffe066',
              fontSize: 44,
              fontWeight: 900,
              letterSpacing: 6,
              borderRadius: 8,
              border: `4px double #ffe066`,
              boxShadow: `0 10px 24px rgba(198,40,40,0.6), 0 0 0 4px rgba(198,40,40,0.15)`,
              textShadow: `0 2px 5px rgba(0,0,0,0.5)`,
            }}>
              {props.keyPoint}
            </span>
          </div>
        </div>
      ) : null}

      {/* v10.7.4：3 条要点属于内容不属于封面，已删除 */}


      {/* 期号（左上角，与 logo 同行）—— 空则不渲染 */}
      {props.issueNo && props.issueNo.trim() ? (
      <div style={{
        position: 'absolute',
        top: 336,
        left: 220,
        opacity: secOpacity,
        textAlign: 'left',
      }}>
        <span style={{
          display: 'inline-block',
          padding: '5px 12px',
          background: props.themeMain,
          color: props.themeAccent,
          fontSize: 18,
          fontWeight: 800,
          letterSpacing: 0,
          borderRadius: 6,
          border: `1.5px solid ${props.themeAccent}`,
          boxShadow: `0 3px 10px rgba(0,0,0,0.4)`,
        }}>{props.issueNo}</span>
      </div>
      ) : null}

      {/* 底部来源 —— 空则不渲染；超出绿框宽度自动省略号截断（辉哥 2026-07-24） */}
      {props.sourceText && props.sourceText.trim() ? (
      <div style={{
        position: 'absolute',
        top: 1300,
        left: 200,
        right: 200,
        textAlign: 'center',
        opacity: secOpacity * 0.95,
      }}>
        <span style={{
          display: 'inline-flex', alignItems: 'center', justifyContent: 'flex-start', gap: 10,
          maxWidth: '100%',
          boxSizing: 'border-box',
          padding: '12px 40px',
          background: `linear-gradient(135deg, ${props.themeAccent}, #b8860b)`,
          color: props.themeMain,
          fontSize: 28,
          fontWeight: 900,
          letterSpacing: 2,
          borderRadius: 12,
          boxShadow: `0 6px 18px rgba(0,0,0,0.5), inset 0 0 0 2px ${props.themeMain}22`,
        }}>
          <span style={{ flexShrink: 0 }}>🛡️</span>
          <span style={{
            overflow: 'hidden',
            textOverflow: 'ellipsis',
            whiteSpace: 'nowrap',
            minWidth: 0,
          }}>{props.sourceText}</span>
        </span>
      </div>
      ) : null}

      {/* 双平台安全区调试辅助线 */}
      {props.showSafeGuide && (
        <>
          <div style={{ position: 'absolute', top: 0, left: 0, right: 0, height: SAFE.topGuard, background: 'rgba(255,0,0,0.15)', border: '2px dashed red' }} />
          <div style={{ position: 'absolute', bottom: 0, left: 0, right: 0, height: SAFE.bottomGuard, background: 'rgba(255,140,0,0.18)', border: '2px dashed orange' }} />
          <div style={{ position: 'absolute', top: 0, bottom: 0, left: 0, width: SAFE.leftGuard, background: 'rgba(255,0,0,0.15)' }} />
          <div style={{ position: 'absolute', top: 0, bottom: 0, right: 0, width: 1080 - SAFE.rightGuard, background: 'rgba(255,140,0,0.18)' }} />
          <div style={{ position: 'absolute', top: SAFE.safeTop, left: SAFE.safeLeft, right: 1080 - SAFE.safeRight, bottom: 1920 - SAFE.safeBottom, border: '3px solid #00ff44' }} />
        </>
      )}
    </AbsoluteFill>
  );
};
