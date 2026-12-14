import React from 'react';
import {
  AbsoluteFill,
  Audio,
  Img,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
  staticFile,
} from 'remotion';
import { SAFE } from './Cover';

export type EndingExperienceProps = {
  title: string;
  subtitle: string;
  guide: string;
  tagText: string;
  hookText: string;
  themeMain: string;       // 炭黑暗底 (#181214)
  themeMainDark: string;   // 暗黑 (#0d0708)
  themeAccent: string;     // 警戒黄强调 (#facc15)
  themeHighlight: string;  // 警示红 (#e11d48)
  titleColor: string;
  subtitleColor: string;
  guideColor: string;
  titleSize: number;
  subtitleSize: number;
  guideSize: number;
  titleBold: boolean;
  subtitleBold?: boolean;
  guideBold: boolean;
  logoPath?: string;
  logoEnabled: boolean;
  audioEnabled: boolean;
  audioPath?: string;
  audioVolume: number;
  audioPlaybackRate: number;
  durationFrames: number;
  showSafeGuide: boolean;
};

export const DEFAULT_ENDING_EXPERIENCE_PROPS: EndingExperienceProps = {
  title: '芋灵辉 · 农业创业避坑指南',
  subtitle: '—— 算透真实成本 · 守住血汗老本 ——',
  guide: '✦ 听行家大实话 · 创业不交学费 ✦',
  tagText: '投资底账 · 避坑指南',
  hookText: '👇 评论区回复【账本】· 领农业真实投资测算模型',
  themeMain: '#181214',
  themeMainDark: '#0d0708',
  themeAccent: '#facc15',
  themeHighlight: '#e11d48',
  titleColor: '#ffffff',
  subtitleColor: '#ffe4e6',
  guideColor: '#fef08a',
  titleSize: 54,
  subtitleSize: 34,
  guideSize: 46,
  titleBold: true,
  subtitleBold: false,
  guideBold: true,
  logoPath: undefined,
  logoEnabled: true,
  audioEnabled: true,
  audioPath: 'ending_audio.wav',
  audioVolume: 1.0,
  audioPlaybackRate: 1.0,
  durationFrames: 90,
  showSafeGuide: false,
};

export const EndingExperience: React.FC<EndingExperienceProps> = (props) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const timelineFrame = frame * (90 / Math.max(1, props.durationFrames - 1));

  const logoScale = spring({ frame: timelineFrame - 6, fps: 30, config: { damping: 12, stiffness: 180 } });
  const pulse = interpolate(timelineFrame % 45, [0, 22, 45], [1, 1.04, 1]);
  const ringScale = interpolate(timelineFrame, [10, 50], [0.8, 1.35], { extrapolateRight: 'clamp' });
  const ringOpacity = interpolate(timelineFrame, [10, 30, 50], [0.8, 0.4, 0], { extrapolateRight: 'clamp' });

  const titleProgress = spring({ frame: timelineFrame - 14, fps: 30, config: { damping: 14 } });
  const subProgress = spring({ frame: timelineFrame - 22, fps: 30, config: { damping: 14 } });
  const guideProgress = spring({ frame: timelineFrame - 30, fps: 30, config: { damping: 14 } });

  const hasLogo = props.logoEnabled && props.logoPath;

  return (
    <AbsoluteFill
      style={{
        background: `
          radial-gradient(ellipse at center, rgba(225,29,72,0.25) 0%, transparent 65%),
          linear-gradient(180deg,
            #0d0708 0%,
            ${props.themeMainDark} 18%,
            ${props.themeMain} 48%,
            ${props.themeMain} 55%,
            ${props.themeMainDark} 85%,
            #0d0708 100%)
        `,
        fontFamily: '"PingFang SC","Songti SC","STSong",sans-serif',
      }}
    >
      {props.audioEnabled && (
        <Audio
          src={staticFile(props.audioPath || 'ending_audio.wav')}
          volume={props.audioVolume}
          playbackRate={props.audioPlaybackRate}
        />
      )}

      {/* 顶部/底部边界条 */}
      <div style={{ position: 'absolute', top: SAFE.safeTop, left: 0, width: '100%', height: 6, background: props.themeAccent }} />
      <div style={{ position: 'absolute', top: SAFE.safeBottom - 6, right: 0, width: '100%', height: 6, background: props.themeAccent }} />

      {/* 黄红双线外框（严格对齐政策解读 680px 安全区规范） */}
      <div style={{
        position: 'absolute',
        top: SAFE.safeTop + 24, left: 200, right: 200,
        bottom: 1920 - SAFE.safeBottom + 24,
        border: `2px solid ${props.themeAccent}88`,
        pointerEvents: 'none',
      }} />
      <div style={{
        position: 'absolute',
        top: SAFE.safeTop + 36, left: 212, right: 212,
        bottom: 1920 - SAFE.safeBottom + 36,
        border: `1px solid ${props.themeAccent}44`,
        pointerEvents: 'none',
      }} />

      {/* 顶部胶囊 */}
      <div style={{
        position: 'absolute', top: 380, left: 0, width: '100%', textAlign: 'center',
      }}>
        <span style={{
          display: 'inline-block',
          padding: '10px 32px',
          background: `rgba(24,18,20, 0.85)`,
          color: props.themeAccent,
          fontSize: 26,
          fontWeight: 800,
          letterSpacing: 4,
          borderRadius: 20,
          border: `1.5px solid ${props.themeAccent}`,
          boxShadow: `0 4px 16px rgba(0,0,0,0.5)`,
        }}>
          {props.tagText}
        </span>
      </div>

      {/* 中心 Logo 区域 */}
      <div style={{
        position: 'absolute', top: 510, left: 0, width: '100%',
        display: 'flex', justifyContent: 'center', alignItems: 'center',
      }}>
        <div style={{ position: 'relative', width: 220, height: 220 }}>
          {/* 水波纹扩散光环 */}
          <div style={{
            position: 'absolute', inset: -20,
            borderRadius: '50%',
            border: `3px solid ${props.themeHighlight}`,
            transform: `scale(${ringScale})`,
            opacity: ringOpacity,
          }} />
          {/* 发光主体 */}
          <div style={{
            width: 220, height: 220,
            borderRadius: '50%',
            background: `radial-gradient(circle, #be123c 0%, ${props.themeMainDark} 90%)`,
            border: `5px solid ${props.themeAccent}`,
            boxShadow: `0 0 32px rgba(225,29,72, 0.6), inset 0 0 20px rgba(0,0,0,0.6)`,
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            transform: `scale(${Math.max(0, logoScale) * pulse})`,
            overflow: 'hidden',
          }}>
            {hasLogo ? (
              <Img
                src={staticFile(props.logoPath as string)}
                style={{ width: '82%', height: '82%', objectFit: 'contain' }}
              />
            ) : (
              <div style={{
                color: '#ffffff', fontSize: 68, fontWeight: 900,
                letterSpacing: 4, textShadow: `0 3px 10px rgba(0,0,0,0.5)`,
              }}>
                ⚠️
              </div>
            )}
          </div>
        </div>
      </div>

      {/* 主标题 */}
      <div style={{
        position: 'absolute', top: 825, left: 0, width: '100%', textAlign: 'center',
        padding: '0 50px', boxSizing: 'border-box',
        opacity: titleProgress, transform: `translateY(${(1 - titleProgress) * 24}px)`,
      }}>
        <div style={{
          color: props.titleColor,
          fontSize: props.titleSize || 54,
          fontWeight: props.titleBold ? 900 : 700,
          letterSpacing: 3,
          whiteSpace: 'nowrap',
          textShadow: `0 4px 18px rgba(0,0,0,0.8), 0 0 24px rgba(225,29,72, 0.45)`,
        }}>
          {props.title}
        </div>
      </div>

      {/* 副标题 */}
      <div style={{
        position: 'absolute', top: 935, left: 0, width: '100%', textAlign: 'center',
        padding: '0 50px', boxSizing: 'border-box',
        opacity: subProgress, transform: `translateY(${(1 - subProgress) * 20}px)`,
      }}>
        <div style={{
          color: props.subtitleColor,
          fontSize: props.subtitleSize || 34,
          fontWeight: props.subtitleBold ? 900 : 500,
          letterSpacing: 2,
          whiteSpace: 'nowrap',
          textShadow: `0 2px 10px rgba(0,0,0,0.7)`,
        }}>
          {props.subtitle}
        </div>
      </div>

      {/* 行动号召引导语 */}
      <div style={{
        position: 'absolute', top: 1040, left: 0, width: '100%', textAlign: 'center',
        opacity: guideProgress, transform: `scale(${interpolate(guideProgress, [0, 1], [0.92, 1])})`,
      }}>
        <span style={{
          display: 'inline-block',
          padding: '16px 44px',
          background: `linear-gradient(135deg, ${props.themeAccent}, #fef08a)`,
          color: '#881337',
          fontSize: props.guideSize,
          fontWeight: props.guideBold ? 900 : 700,
          letterSpacing: 4,
          borderRadius: 36,
          boxShadow: `0 8px 24px rgba(250,204,21, 0.55), inset 0 -2px 0 rgba(0,0,0,0.2)`,
          border: '2px solid #ffffff',
        }}>
          {props.guide}
        </span>
      </div>

      {/* 私域转化引导卡片 */}
      <div style={{
        position: 'absolute', top: 1180, left: 0, width: '100%', textAlign: 'center',
        opacity: guideProgress,
      }}>
        <div style={{
          display: 'inline-flex',
          alignItems: 'center',
          justifyContent: 'center',
          padding: '14px 36px',
          background: 'rgba(24,18,20, 0.9)',
          borderRadius: 999,
          border: `1.5px dashed ${props.themeAccent}`,
          boxShadow: '0 6px 20px rgba(0,0,0,0.5)',
        }}>
          <span style={{
            color: '#fef08a',
            fontSize: 30,
            fontWeight: 800,
            letterSpacing: 2,
          }}>
            {props.hookText}
          </span>
        </div>
      </div>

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
