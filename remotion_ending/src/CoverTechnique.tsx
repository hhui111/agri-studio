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
 * 农技实操 / 种植管护专属封面 (CoverTechnique)
 * 目标受众：种植户、大棚主、果农菜农、新农人 · 重实操 · 讲要点
 * 视觉基调：农研深墨绿 + 嫩芽青绿/金黄强调 + 醒目实操印章
 */

export type CoverTechniqueProps = {
  categoryTag: string;      // 顶部胶囊 "🌱 农技实操" / "🌾 种植高产" / "🧪 病虫害防控"
  mainTitle: string;         // 主标题
  keyPoint: string;          // 核心实操口诀/印章
  sourceText: string;        // 来源标识 "来源：芋灵辉农技专家组 · 实操档案"
  issueNo: string;           // 栏目/期号 "农技第 035 期"
  themeMain: string;         // 深墨绿底 (#092e1b)
  themeAccent: string;       // 嫩绿/金黄强调 (#84cc16 / #fbbf24)
  themeHighlight: string;    // 高亮章印色 (#10b981 / #059669)
  bgPath?: string;
  bgEnabled: boolean;
  logoPath?: string;
  logoEnabled: boolean;
  showSafeGuide: boolean;
};

export const DEFAULT_COVER_TECHNIQUE_PROPS: CoverTechniqueProps = {
  categoryTag: '🌱 农技实操 · 田间必读',
  mainTitle: '高产种植管护技术指南·田间精细实操',
  keyPoint: '看清长势对症·精准水肥管护',
  sourceText: '来源：芋灵辉农技实战中心',
  issueNo: '田间管护技术实操专刊',
  themeMain: '#092e1b',
  themeAccent: '#84cc16',
  themeHighlight: '#059669',
  bgPath: undefined,
  bgEnabled: false,
  logoPath: undefined,
  logoEnabled: false,
  showSafeGuide: false,
};

export const CoverTechnique: React.FC<CoverTechniqueProps> = (props) => {
  const frame = useCurrentFrame();

  const HOLD_FRAMES = 24;
  const isHolding = frame < HOLD_FRAMES;
  const animFrame = Math.max(frame - HOLD_FRAMES, 0);

  const stampScale = isHolding ? 1 : interpolate(animFrame, [0, 24], [1, 1.05], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const tagY = isHolding ? 0 : interpolate(animFrame, [0, 18], [0, -4], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const titleY = isHolding ? 0 : interpolate(animFrame, [0, 22], [0, -6], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const stampRot = isHolding ? -5 : interpolate(animFrame, [0, 24], [-5, -4], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const stampBreath = interpolate(frame % 90, [0, 45, 90], [1, 1.02, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  const hasBg = props.bgEnabled && props.bgPath;
  const hasLogo = props.logoEnabled && props.logoPath;

  const wrappedTitle = smartWrapTitle(props.mainTitle);
  const titleLines = wrappedTitle.lines;
  const longestChars = Math.max(1, ...titleLines.map((line) => Array.from(line).length));
  let titleSize = Math.floor((530 - Math.max(0, longestChars - 1) * 4) / Math.max(wrappedTitle.maxVisualUnits, 1));
  titleSize = Math.max(38, Math.min(titleSize, 66));

  return (
    <AbsoluteFill
      style={{
        background: `
          radial-gradient(ellipse at top left, rgba(16,185,129,0.18), transparent 55%),
          radial-gradient(ellipse at bottom right, rgba(132,204,22,0.15), transparent 55%),
          linear-gradient(180deg,
            #03140c 0%,
            #072416 12%,
            #0d3d25 42%,
            #145233 50%,
            #0d3d25 58%,
            #072416 88%,
            #03140c 100%)
        `,
        fontFamily: '"PingFang SC","Songti SC","STSong",sans-serif',
      }}
    >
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
                rgba(3,20,12,0.96) 0%,
                rgba(7,36,22,0.85) 15%,
                rgba(13,61,37,0.55) 45%,
                rgba(13,61,37,0.55) 55%,
                rgba(7,36,22,0.85) 85%,
                rgba(3,20,12,0.96) 100%)`,
            }}
          />
        </>
      )}

      {/* 顶部/底部绿金边框（安全区边界） */}
      <div style={{ position: 'absolute', top: SAFE.safeTop, left: 0, width: '100%', height: 6, background: props.themeAccent }} />
      <div style={{ position: 'absolute', top: SAFE.safeBottom - 6, right: 0, width: '100%', height: 6, background: props.themeAccent }} />

      {/* 内圈细边框 */}
      <div style={{
        position: 'absolute',
        top: SAFE.safeTop + 24, left: 200, right: 200,
        bottom: 1920 - SAFE.safeBottom + 24,
        border: `2px solid ${props.themeAccent}66`,
        pointerEvents: 'none',
      }} />

      {/* 顶部胶囊标签 */}
      <div style={{
        position: 'absolute', top: 450, left: 220, right: 220, textAlign: 'center',
        transform: `translateY(${tagY}px)`,
      }}>
        <span style={{
          display: 'inline-block',
          padding: '18px 46px',
          background: `linear-gradient(135deg, ${props.themeAccent}, #a3e635)`,
          color: props.themeMain,
          fontSize: 44,
          fontWeight: 900,
          letterSpacing: 4,
          borderRadius: 36,
          boxShadow: `0 8px 26px rgba(132,204,22,0.5), inset 0 -3px 0 rgba(0,0,0,0.15)`,
          border: `3px solid #ffffff`,
        }}>
          {props.categoryTag}
        </span>
      </div>

      {/* 右上角 Logo */}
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
            boxShadow: `0 0 0 3px #fff, 0 0 24px rgba(132,204,22,0.55)`,
            overflow: 'hidden',
          }}>
            <Img
              src={staticFile(props.logoPath as string)}
              style={{ width: '100%', height: '100%', objectFit: 'contain' }}
            />
          </div>
        </div>
      )}

      {/* 主标题 */}
      <div style={{
        position: 'absolute',
        top: 660,
        left: 220,
        right: 220,
        textAlign: 'center',
        transform: `translateY(${titleY}px)`,
      }}>
        {(() => {
          const lineStyleBase: React.CSSProperties = {
            display: 'inline-block',
            padding: '22px 44px',
            background: 'linear-gradient(135deg, #ffffff 0%, #ecfdf5 100%)',
            color: props.themeMain,
            fontSize: titleSize + 6,
            fontWeight: 900,
            letterSpacing: 4,
            lineHeight: 1.15,
            boxShadow: '0 12px 30px rgba(0,0,0,0.4), 5px 5px 0 rgba(132,204,22,0.9)',
            textShadow: '0 1px 2px rgba(0,0,0,0.12)',
            fontFamily: '"PingFang SC","Songti SC","STSong",sans-serif',
            maxWidth: '100%',
            width: '100%',
            boxSizing: 'border-box',
            border: `3px solid ${props.themeAccent}`,
            whiteSpace: 'nowrap',
          };
          const renderHighlighted = (text: string) => {
            const parts = text.split(/(\d+(?:\.\d+)?[亩万元%倍天瓶斤]?|\d{4}[-年])/g);
            return parts.map((p, i) => {
              if (/\d/.test(p)) {
                return <span key={i} style={{
                  color: '#e11d48',
                  fontSize: '1.15em',
                  fontWeight: 900,
                  textShadow: '0 2px 4px rgba(225,29,72,0.3)',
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

      {/* 核心实操口诀/章印 */}
      {props.keyPoint ? (
        <div style={{
          position: 'absolute',
          top: 1100,
          left: 0,
          width: '100%',
          textAlign: 'center',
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
              background: `linear-gradient(135deg, ${props.themeHighlight}, #047857)`,
              color: '#fef08a',
              fontSize: 44,
              fontWeight: 900,
              letterSpacing: 6,
              borderRadius: 8,
              border: `4px double #fef08a`,
              boxShadow: `0 10px 24px rgba(5,150,105,0.6), 0 0 0 4px rgba(5,150,105,0.15)`,
              textShadow: `0 2px 5px rgba(0,0,0,0.5)`,
            }}>
              {props.keyPoint}
            </span>
          </div>
        </div>
      ) : null}

      {/* 期号 */}
      {props.issueNo && props.issueNo.trim() ? (
        <div style={{
          position: 'absolute',
          top: 336,
          left: 220,
          textAlign: 'left',
        }}>
          <span style={{
            display: 'inline-block',
            padding: '5px 12px',
            background: props.themeMain,
            color: props.themeAccent,
            fontSize: 18,
            fontWeight: 800,
            borderRadius: 6,
            border: `1.5px solid ${props.themeAccent}`,
            boxShadow: `0 3px 10px rgba(0,0,0,0.4)`,
          }}>{props.issueNo}</span>
        </div>
      ) : null}

      {/* 来源 */}
      {props.sourceText && props.sourceText.trim() ? (
        <div style={{
          position: 'absolute',
          top: 1350,
          left: 220,
          right: 220,
          textAlign: 'center',
        }}>
          <span style={{
            color: `${props.themeAccent}dd`,
            fontSize: 22,
            fontWeight: 700,
            letterSpacing: 2,
            textShadow: '0 2px 4px rgba(0,0,0,0.6)',
          }}>{props.sourceText}</span>
        </div>
      ) : null}

      {/* 调试辅助线 */}
      {props.showSafeGuide && (
        <div style={{
          position: 'absolute',
          top: SAFE.safeTop, left: SAFE.safeLeft,
          right: 1080 - SAFE.safeRight, bottom: 1920 - SAFE.safeBottom,
          border: '2px dashed #00ff00', pointerEvents: 'none',
        }} />
      )}
    </AbsoluteFill>
  );
};
