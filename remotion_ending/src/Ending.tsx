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

export type EndingProps = {
  title: string;
  subtitle: string;
  guide: string;
  bgColor1: string;
  bgColor2: string;
  titleColor: string;
  subtitleColor: string;
  guideColor: string;
  ringColor: string;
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

export const DEFAULT_ENDING_PROPS: EndingProps = {
  title: '芋灵辉 · 懂地更懂你',
  subtitle: '科学种植 · 科技兴农',
  guide: '✦ 点赞 · 收藏 · 关注 ✦',
  bgColor1: '#faecc4',       // 米黄底（与封面统一）
  bgColor2: '#f7dfae',       // 米黄底渐变
  titleColor: '#c62828',     // 中国红标题
  subtitleColor: '#5c4020',  // 深褐副标题
  guideColor: '#b8860b',     // 金色引导语
  ringColor: '#c62828',      // 红色光环
  titleSize: 82,
  subtitleSize: 42,
  guideSize: 48,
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

/**
 * 片尾（v10.5 · 与招商海报封面统一风格）
 * 目标受众：40-60岁男性老板/农户
 * 布局遵守抖音+视频号双平台安全区（y ∈ [280, 1400]，x ∈ [80, 880]）
 * 视觉体系：
 *   - 米黄宣纸底（与封面同基调）
 *   - 顶部+底部大红条框（呼应封面）
 *   - Logo 圆章 + 红色双环脉动
 *   - 中国红主标题 + 深褐副标题 + 金色引导语（层次清晰）
 *   - "关注不迷路"式招商海报老板友好话术
 */
export const Ending: React.FC<EndingProps> = (props) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  // 原设计时间轴完整走到 90f；短片尾按目标帧数等比压缩，而不是截掉后半段。
  const timelineFrame = frame * (90 / Math.max(1, props.durationFrames - 1));

  // Logo 弹入 (0-25f)
  const logoScale = spring({
    frame: timelineFrame,
    fps,
    config: { damping: 12, stiffness: 120, mass: 0.6 },
  });

  const ringPulse1 = interpolate(
    timelineFrame % 60,
    [0, 30, 60],
    [1, 1.08, 1],
    { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' },
  );
  const ringPulse2 = interpolate(
    timelineFrame % 60,
    [0, 30, 60],
    [1, 1.15, 1],
    { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' },
  );

  const titleOpacity = interpolate(timelineFrame, [8, 26], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const titleY = interpolate(timelineFrame, [8, 26], [40, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  const subOpacity = interpolate(timelineFrame, [18, 36], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const subY = interpolate(timelineFrame, [18, 36], [20, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  const guideOpacity = interpolate(timelineFrame, [28, 46], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const guideScale = interpolate(
    timelineFrame % 50,
    [0, 25, 50],
    [1, 1.05, 1],
    { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' },
  );

  // 顶部/底部条弹入宽度
  const barWidth = interpolate(timelineFrame, [4, 24], [0, 100], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  // 光晕扫过（40-90f，与封面时长一致）
  const shineX = interpolate(timelineFrame, [40, 90], [-300, 1380], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const shineOpacity = interpolate(
    timelineFrame,
    [40, 65, 90],
    [0, 0.4, 0],
    { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' },
  );

  // v10.9.5 极浅沙漏渐变（辉哥指令：颜色浅一些）：上下略暗但保留米黄暖色，中间最亮
  const paperTexture: React.CSSProperties = {
    background: `
      radial-gradient(ellipse at top left, rgba(0,0,0,0.04), transparent 60%),
      radial-gradient(ellipse at bottom right, rgba(0,0,0,0.04), transparent 60%),
      linear-gradient(180deg,
        ${props.bgColor1} 0%,
        ${props.bgColor1} 10%,
        ${props.bgColor2} 45%,
        ${props.bgColor2} 55%,
        ${props.bgColor1} 90%,
        ${props.bgColor1} 100%),
      linear-gradient(180deg,
        rgba(0,0,0,0.08) 0%,
        rgba(0,0,0,0.00) 25%,
        rgba(0,0,0,0.00) 75%,
        rgba(0,0,0,0.08) 100%)
    `,
  };

  return (
    <AbsoluteFill
      style={{
        ...paperTexture,
        fontFamily:
          '"PingFang SC","Hiragino Sans GB","Microsoft YaHei","Songti SC","STSong","Noto Sans CJK SC",serif',
        overflow: 'hidden',
      }}
    >
      {/* 音效：品牌收尾 sting */}
      {props.audioEnabled && props.audioPath && (
        <Audio
          src={staticFile(props.audioPath)}
          volume={props.audioVolume}
          playbackRate={props.audioPlaybackRate}
        />
      )}

      {/* 顶部/底部红条（v10.5.3 视觉居中：用 x 交集对称） */}
      <div style={{ position: 'absolute', top: SAFE.safeTop, left: 0, width: `${barWidth}%`, height: 24, background: props.titleColor }} />
      <div style={{ position: 'absolute', top: SAFE.safeBottom - 24, right: 0, width: `${barWidth}%`, height: 24, background: props.titleColor }} />

      {/* 内圈金色细边（v10.5.3 视觉左右居中） */}
      <div style={{
        position: 'absolute',
        top: SAFE.safeTop + 24, left: 200, right: 200,
        bottom: 1920 - SAFE.safeBottom + 24,
        border: `3px solid ${props.guideColor}`,
        pointerEvents: 'none',
      }} />
      <div style={{
        position: 'absolute',
        top: SAFE.safeTop + 40, left: 216, right: 216,
        bottom: 1920 - SAFE.safeBottom + 40,
        border: `1px solid ${props.guideColor}88`,
        pointerEvents: 'none',
      }} />

      {/* 光晕扫过 */}
      <div
        style={{
          position: 'absolute',
          top: 0,
          left: shineX,
          width: 260,
          height: '100%',
          background:
            'linear-gradient(90deg, transparent, rgba(255,255,255,0.35), transparent)',
          opacity: shineOpacity,
          filter: 'blur(24px)',
          pointerEvents: 'none',
          transform: 'skewX(-15deg)',
        }}
      />

      {/* 顶部品牌横幅（"感谢观看" - 与封面顶部横幅呼应） */}
      <div style={{
        position: 'absolute', top: 340, left: 0, width: '100%',
        textAlign: 'center',
      }}>
        <span style={{
          display: 'inline-block',
          padding: '16px 56px',
          fontSize: 40,
          color: '#fff',
          fontWeight: 900,
          letterSpacing: 10,
          background: props.titleColor,
          borderTop: `3px solid ${props.guideColor}`,
          borderBottom: `3px solid ${props.guideColor}`,
          boxShadow: '0 6px 24px rgba(0,0,0,0.25)',
        }}>
          感谢观看
        </span>
      </div>

      {/* 双环脉动（红色，围绕 logo） */}
      <div
        style={{
          position: 'absolute',
          left: 540 - 170,
          top: 620 - 170,
          width: 340,
          height: 340,
          border: `2px solid ${props.ringColor}30`,
          borderRadius: '50%',
          transform: `scale(${ringPulse2})`,
        }}
      />
      <div
        style={{
          position: 'absolute',
          left: 540 - 150,
          top: 620 - 150,
          width: 300,
          height: 300,
          border: `6px solid ${props.ringColor}60`,
          borderRadius: '50%',
          transform: `scale(${ringPulse1})`,
        }}
      />

      {/* Logo 弹入（v10.5 中心上移到 620，与整体重心对齐） */}
      {props.logoEnabled && props.logoPath && (
        <div
          style={{
            position: 'absolute',
            left: 540 - 100,
            top: 620 - 100,
            width: 200,
            height: 200,
            transform: `scale(${logoScale})`,
            transformOrigin: 'center',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            borderRadius: '50%',
            overflow: 'hidden',
            background: '#fff',
            boxShadow: `0 10px 40px rgba(0,0,0,0.2), 0 0 0 4px ${props.titleColor}, 0 0 0 8px ${props.guideColor}`,
          }}
        >
          <Img
            src={staticFile('logo.png')}
            style={{ width: '90%', height: '90%', objectFit: 'contain' }}
          />
        </div>
      )}

      {/* 主标题（v10.5 中国红大字，模仿封面主标题风格） */}
      <div
        style={{
          position: 'absolute',
          top: 900 - props.titleSize / 2,
          left: 0,
          width: '100%',
          textAlign: 'center',
          padding: `0 ${SAFE.leftGuard + 40}px`,
          boxSizing: 'border-box',
          fontSize: props.titleSize,
          color: props.titleColor,
          fontWeight: props.titleBold ? 900 : 500,
          letterSpacing: 6,
          opacity: titleOpacity,
          transform: `translateY(${titleY}px)`,
          textShadow: props.titleBold
            ? `3px 3px 0 ${props.guideColor}, 4px 4px 10px rgba(0,0,0,0.15)`
            : 'none',
        }}
      >
        {props.title}
      </div>

      {/* 副标题（深褐色，带装饰线，与封面地点副标题呼应） */}
      <div
        style={{
          position: 'absolute',
          top: 1030,
          left: 0,
          width: '100%',
          textAlign: 'center',
          opacity: subOpacity,
          transform: `translateY(${subY}px)`,
        }}
      >
        <div style={{
          display: 'inline-flex', alignItems: 'center', gap: 24,
        }}>
          <span style={{ width: 80, height: 2, background: props.subtitleColor }} />
          <span style={{
            fontSize: props.subtitleSize,
            color: props.subtitleColor,
            fontWeight: props.subtitleBold ? 900 : 500,
            letterSpacing: 6,
          }}>{props.subtitle}</span>
          <span style={{ width: 80, height: 2, background: props.subtitleColor }} />
        </div>
      </div>

      {/* 引导语（v10.5 金色胶囊底+呼吸缩放） */}
      <div
        style={{
          position: 'absolute',
          top: 1170,
          left: 0,
          width: '100%',
          textAlign: 'center',
          opacity: guideOpacity,
          transform: `scale(${guideScale})`,
          transformOrigin: 'center',
        }}
      >
        <span style={{
          display: 'inline-block',
          padding: '18px 48px',
          fontSize: props.guideSize,
          color: '#fff',
          fontWeight: props.guideBold ? 900 : 500,
          letterSpacing: 6,
          background: `linear-gradient(135deg, ${props.guideColor}, #d4a24c)`,
          border: `3px solid ${props.titleColor}`,
          borderRadius: 999,
          boxShadow: `0 8px 24px rgba(0,0,0,0.2), 0 0 30px ${props.guideColor}40`,
          textShadow: `0 2px 4px rgba(0,0,0,0.3)`,
        }}>
          {props.guide}
        </span>
      </div>

      {/* 联系钩子（v10.5.2：抖音合规版 — 不出现"微信/手机/私信"等站外导流词，改用平台安全话术） */}
      <div style={{
        position: 'absolute',
        top: 1290,
        left: 0,
        width: '100%',
        textAlign: 'center',
        opacity: subOpacity,
      }}>
        <div style={{
          display: 'inline-flex',
          alignItems: 'center',
          gap: 16,
          padding: '8px 28px',
          background: '#2d4a2d',
          border: `2px solid ${props.guideColor}`,
          borderRadius: 999,
          fontSize: 30,
          color: '#faecc4',
          fontWeight: 800,
          letterSpacing: 3,
          boxShadow: '0 4px 12px rgba(0,0,0,0.2)',
        }}>
          <span>👇 主页看更多</span>
          <span style={{ opacity: 0.5 }}>·</span>
          <span>评论区聊需求</span>
        </div>
      </div>

      {/* v10.5 安全区可视化 */}
      {props.showSafeGuide && (
        <>
          <div style={{ position: 'absolute', top: 0, left: 0, right: 0, height: SAFE.topGuard, background: 'rgba(255,0,0,0.15)', border: '2px dashed #ff3333', pointerEvents: 'none' }}>
            <span style={{ position: 'absolute', top: 20, left: 20, color: '#fff', background: '#c00', padding: '4px 10px', fontSize: 22, fontWeight: 700 }}>顶部禁区</span>
          </div>
          <div style={{ position: 'absolute', top: SAFE.safeBottom, left: 0, right: 0, bottom: 0, background: 'rgba(255,0,0,0.18)', border: '2px dashed #ff3333', pointerEvents: 'none' }}>
            <span style={{ position: 'absolute', top: 20, left: 20, color: '#fff', background: '#c00', padding: '4px 10px', fontSize: 22, fontWeight: 700 }}>底部禁区</span>
          </div>
          <div style={{ position: 'absolute', top: SAFE.safeTop, right: 0, width: SAFE.rightGuard, bottom: 1920 - SAFE.safeBottom, background: 'rgba(255,200,0,0.15)', border: '2px dashed #f5a', pointerEvents: 'none' }}>
            <span style={{ position: 'absolute', top: '50%', right: 10, transform: 'rotate(90deg) translateY(-50%)', color: '#fff', background: '#c60', padding: '2px 8px', fontSize: 18, fontWeight: 700 }}>抖音右栏</span>
          </div>
          <div style={{ position: 'absolute', top: SAFE.safeTop, left: 0, width: SAFE.leftGuard, bottom: 1920 - SAFE.safeBottom, background: 'rgba(255,200,0,0.15)', border: '2px dashed #f5a', pointerEvents: 'none' }}>
            <span style={{ position: 'absolute', top: '50%', left: 10, transform: 'rotate(-90deg) translateY(-50%)', color: '#fff', background: '#c60', padding: '2px 8px', fontSize: 18, fontWeight: 700 }}>视频号左栏</span>
          </div>
          <div style={{ position: 'absolute', top: 240, left: 0, right: 0, height: 1440, border: '3px dashed #00ff88', pointerEvents: 'none' }}>
            <span style={{ position: 'absolute', top: 10, left: '50%', transform: 'translateX(-50%)', color: '#000', background: '#0f8', padding: '4px 10px', fontSize: 20, fontWeight: 700 }}>视频号 3:4 关键区</span>
          </div>
        </>
      )}
    </AbsoluteFill>
  );
};
