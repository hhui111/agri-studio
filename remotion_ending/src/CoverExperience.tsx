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
 * 避坑实录 / 投资实战专属封面 (CoverExperience)
 * 目标受众：返乡创业新农人、农业投资老板、跨界投资者 · 怕踩雷 · 要看真实底账
 * 视觉基调：炭黑暗红警示底色 + 高饱和警戒黄与红字强对比 + 醒目避坑警戒印章
 */

export type CoverExperienceProps = {
  categoryTag: string;      // 顶部胶囊 "⚠️ 农业投资 · 血泪避坑" / "💡 行家底账"
  mainTitle: string;         // 主标题
  keyPoint: string;          // 核心避坑印章 "账没算透·先别掏钱"
  sourceText: string;        // 来源标识 "来源：芋灵辉农业投资避坑实录"
  issueNo: string;           // 栏目/期号 "避坑第 021 期"
  themeMain: string;         // 炭黑暗底 (#181214)
  themeAccent: string;       // 警戒黄强调 (#facc15)
  themeHighlight: string;    // 警示大红 (#e11d48)
  bgPath?: string;
  bgEnabled: boolean;
  logoPath?: string;
  logoEnabled: boolean;
  showSafeGuide: boolean;
};

export const DEFAULT_COVER_EXPERIENCE_PROPS: CoverExperienceProps = {
  categoryTag: '⚠️ 农业投资 · 血泪避坑',
  mainTitle: '农业创业投资避坑指南·算清核心底账',
  keyPoint: '账目算透核清·切忌盲目投资',
  sourceText: '来源：芋灵辉农业投资避坑实战库',
  issueNo: '农业投资排雷实战专刊',
  themeMain: '#181214',
  themeAccent: '#facc15',
  themeHighlight: '#e11d48',
  bgPath: undefined,
  bgEnabled: false,
  logoPath: undefined,
  logoEnabled: false,
  showSafeGuide: false,
};

export const CoverExperience: React.FC<CoverExperienceProps> = (props) => {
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
          radial-gradient(ellipse at top left, rgba(225,29,72,0.22), transparent 55%),
          radial-gradient(ellipse at bottom right, rgba(250,204,21,0.15), transparent 55%),
          linear-gradient(180deg,
            #0d0708 0%,
            #181214 12%,
            #2b181e 42%,
            #381c24 50%,
            #2b181e 58%,
            #181214 88%,
            #0d0708 100%)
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
                rgba(13,7,8,0.96) 0%,
                rgba(24,18,20,0.85) 15%,
                rgba(43,24,30,0.55) 45%,
                rgba(43,24,30,0.55) 55%,
                rgba(24,18,20,0.85) 85%,
                rgba(13,7,8,0.96) 100%)`,
            }}
          />
        </>
      )}

      {/* 顶部/底部警戒黄边框 */}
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
          background: `linear-gradient(135deg, ${props.themeAccent}, #fef08a)`,
          color: '#881337',
          fontSize: 44,
          fontWeight: 900,
          letterSpacing: 4,
          borderRadius: 36,
          boxShadow: `0 8px 26px rgba(250,204,21,0.55), inset 0 -3px 0 rgba(0,0,0,0.2)`,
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
            boxShadow: `0 0 0 3px #fff, 0 0 24px rgba(250,204,21,0.55)`,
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
            background: 'linear-gradient(135deg, #ffffff 0%, #ffe4e6 100%)',
            color: '#4c0519',
            fontSize: titleSize + 6,
            fontWeight: 900,
            letterSpacing: 4,
            lineHeight: 1.15,
            boxShadow: '0 12px 30px rgba(0,0,0,0.4), 5px 5px 0 rgba(225,29,72,0.9)',
            textShadow: '0 1px 2px rgba(0,0,0,0.12)',
            fontFamily: '"PingFang SC","Songti SC","STSong",sans-serif',
            maxWidth: '100%',
            width: '100%',
            boxSizing: 'border-box',
            border: `3px solid ${props.themeAccent}`,
            whiteSpace: 'nowrap',
          };
          const renderHighlighted = (text: string) => {
            const parts = text.split(/(\d+(?:\.\d+)?[亩万元%倍笔年]?|\d{4}[-年])/g);
            return parts.map((p, i) => {
              if (/\d/.test(p)) {
                return <span key={i} style={{
                  color: props.themeHighlight,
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

      {/* 核心避坑印章 */}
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
              background: `linear-gradient(135deg, ${props.themeHighlight}, #9f1239)`,
              color: '#fef08a',
              fontSize: 44,
              fontWeight: 900,
              letterSpacing: 6,
              borderRadius: 8,
              border: `4px double #fef08a`,
              boxShadow: `0 10px 24px rgba(225,29,72,0.6), 0 0 0 4px rgba(225,29,72,0.2)`,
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
