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
 * 市场行情 / 供求预警专属封面 (CoverMarket)
 * 目标受众：经纪人、代办、批发商、产地大户 · 抓报价 · 盯走势 · 严防压货
 * 视觉基调：玄青/深石墨黑数据端质感 + 行情金/警示红双色强化 + 醒目预警章印
 */

export type CoverMarketProps = {
  categoryTag: string;      // 顶部胶囊 "📊 产地行情 · 供求预警" / "📈 产销动态"
  mainTitle: string;         // 主标题
  keyPoint: string;          // 核心预警章印 "产地走货慢·切忌盲目囤货"
  sourceText: string;        // 来源标识 "来源：全国重点批发市场价格监测网"
  issueNo: string;           // 栏目/期号 "行情第 058 期"
  themeMain: string;         // 玄青深底 (#0b0f19)
  themeAccent: string;       // 行情金强调 (#f59e0b)
  themeHighlight: string;    // 警示红 (#ef4444)
  bgPath?: string;
  bgEnabled: boolean;
  logoPath?: string;
  logoEnabled: boolean;
  showSafeGuide: boolean;
};

export const DEFAULT_COVER_MARKET_PROPS: CoverMarketProps = {
  categoryTag: '📊 产地行情 · 供求预警',
  mainTitle: '全国农产品产销动态·一手供求行情',
  keyPoint: '紧盯一手产销·防止盲目跟风',
  sourceText: '来源：全国重点批发市场价格监测网',
  issueNo: '产地农贸行情监测专刊',
  themeMain: '#0b0f19',
  themeAccent: '#f59e0b',
  themeHighlight: '#ef4444',
  bgPath: undefined,
  bgEnabled: false,
  logoPath: undefined,
  logoEnabled: false,
  showSafeGuide: false,
};

export const CoverMarket: React.FC<CoverMarketProps> = (props) => {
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
          radial-gradient(ellipse at top right, rgba(245,158,11,0.18), transparent 55%),
          radial-gradient(ellipse at bottom left, rgba(239,68,68,0.15), transparent 55%),
          linear-gradient(180deg,
            #05070d 0%,
            #0b0f19 12%,
            #131c2e 42%,
            #1e293b 50%,
            #131c2e 58%,
            #0b0f19 88%,
            #05070d 100%)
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
                rgba(5,7,13,0.96) 0%,
                rgba(11,15,25,0.85) 15%,
                rgba(19,28,46,0.55) 45%,
                rgba(19,28,46,0.55) 55%,
                rgba(11,15,25,0.85) 85%,
                rgba(5,7,13,0.96) 100%)`,
            }}
          />
        </>
      )}

      {/* 顶部/底部金红边框 */}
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
          background: `linear-gradient(135deg, ${props.themeAccent}, #fbbf24)`,
          color: props.themeMain,
          fontSize: 44,
          fontWeight: 900,
          letterSpacing: 4,
          borderRadius: 36,
          boxShadow: `0 8px 26px rgba(245,158,11,0.55), inset 0 -3px 0 rgba(0,0,0,0.2)`,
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
            boxShadow: `0 0 0 3px #fff, 0 0 24px rgba(245,158,11,0.55)`,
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
            background: 'linear-gradient(135deg, #ffffff 0%, #fef3c7 100%)',
            color: props.themeMain,
            fontSize: titleSize + 6,
            fontWeight: 900,
            letterSpacing: 4,
            lineHeight: 1.15,
            boxShadow: '0 12px 30px rgba(0,0,0,0.4), 5px 5px 0 rgba(245,158,11,0.9)',
            textShadow: '0 1px 2px rgba(0,0,0,0.12)',
            fontFamily: '"PingFang SC","Songti SC","STSong",sans-serif',
            maxWidth: '100%',
            width: '100%',
            boxSizing: 'border-box',
            border: `3px solid ${props.themeAccent}`,
            whiteSpace: 'nowrap',
          };
          const renderHighlighted = (text: string) => {
            const parts = text.split(/(\d+(?:\.\d+)?[斤吨元%成毛角]?|\d{4}[-年])/g);
            return parts.map((p, i) => {
              if (/\d/.test(p)) {
                return <span key={i} style={{
                  color: props.themeHighlight,
                  fontSize: '1.15em',
                  fontWeight: 900,
                  textShadow: '0 2px 4px rgba(239,68,68,0.3)',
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

      {/* 核心预警章印 */}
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
              background: `linear-gradient(135deg, ${props.themeHighlight}, #b91c1c)`,
              color: '#fef08a',
              fontSize: 44,
              fontWeight: 900,
              letterSpacing: 6,
              borderRadius: 8,
              border: `4px double #fef08a`,
              boxShadow: `0 10px 24px rgba(239,68,68,0.6), 0 0 0 4px rgba(239,68,68,0.2)`,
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
