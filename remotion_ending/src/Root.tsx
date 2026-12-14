import React from 'react';
import { Composition } from 'remotion';
import { Ending, DEFAULT_ENDING_PROPS } from './Ending';
import { EndingPolicy, DEFAULT_ENDING_POLICY_PROPS } from './EndingPolicy';
import { EndingTechnique, DEFAULT_ENDING_TECHNIQUE_PROPS } from './EndingTechnique';
import { EndingMarket, DEFAULT_ENDING_MARKET_PROPS } from './EndingMarket';
import { EndingExperience, DEFAULT_ENDING_EXPERIENCE_PROPS } from './EndingExperience';
import { Cover, DEFAULT_COVER_PROPS } from './Cover';
import { CoverPolicy, DEFAULT_COVER_POLICY_PROPS } from './CoverPolicy';
import { CoverTechnique, DEFAULT_COVER_TECHNIQUE_PROPS } from './CoverTechnique';
import { CoverMarket, DEFAULT_COVER_MARKET_PROPS } from './CoverMarket';
import { CoverExperience, DEFAULT_COVER_EXPERIENCE_PROPS } from './CoverExperience';
import { CoverDemand, DEFAULT_COVER_DEMAND_PROPS } from './CoverDemand';

export const RemotionRoot: React.FC = () => {
  return (
    <>
      {/* 1. 招商海报体系 (Poster) */}
      <Composition
        id="Ending"
        component={Ending}
        durationInFrames={300}
        fps={30}
        width={1080}
        height={1920}
        defaultProps={DEFAULT_ENDING_PROPS}
      />
      <Composition
        id="Cover"
        component={Cover}
        durationInFrames={300}
        fps={30}
        width={1080}
        height={1920}
        defaultProps={DEFAULT_COVER_PROPS}
      />

      {/* 2. 政策解读体系 (Policy) */}
      <Composition
        id="EndingPolicy"
        component={EndingPolicy}
        durationInFrames={300}
        fps={30}
        width={1080}
        height={1920}
        defaultProps={DEFAULT_ENDING_POLICY_PROPS}
      />
      <Composition
        id="CoverPolicy"
        component={CoverPolicy}
        durationInFrames={300}
        fps={30}
        width={1080}
        height={1920}
        defaultProps={DEFAULT_COVER_POLICY_PROPS}
      />

      {/* 3. 农技实操体系 (Technique) */}
      <Composition
        id="EndingTechnique"
        component={EndingTechnique}
        durationInFrames={300}
        fps={30}
        width={1080}
        height={1920}
        defaultProps={DEFAULT_ENDING_TECHNIQUE_PROPS}
      />
      <Composition
        id="CoverTechnique"
        component={CoverTechnique}
        durationInFrames={300}
        fps={30}
        width={1080}
        height={1920}
        defaultProps={DEFAULT_COVER_TECHNIQUE_PROPS}
      />

      {/* 4. 市场行情体系 (Market) */}
      <Composition
        id="EndingMarket"
        component={EndingMarket}
        durationInFrames={300}
        fps={30}
        width={1080}
        height={1920}
        defaultProps={DEFAULT_ENDING_MARKET_PROPS}
      />
      <Composition
        id="CoverMarket"
        component={CoverMarket}
        durationInFrames={300}
        fps={30}
        width={1080}
        height={1920}
        defaultProps={DEFAULT_COVER_MARKET_PROPS}
      />

      {/* 5. 避坑实录体系 (Experience) */}
      <Composition
        id="EndingExperience"
        component={EndingExperience}
        durationInFrames={300}
        fps={30}
        width={1080}
        height={1920}
        defaultProps={DEFAULT_ENDING_EXPERIENCE_PROPS}
      />
      <Composition
        id="CoverExperience"
        component={CoverExperience}
        durationInFrames={300}
        fps={30}
        width={1080}
        height={1920}
        defaultProps={DEFAULT_COVER_EXPERIENCE_PROPS}
      />
      {/* 路径 C · 找地需求封面 */}
      <Composition
        id="CoverDemand"
        component={CoverDemand}
        durationInFrames={300}
        fps={30}
        width={1080}
        height={1920}
        defaultProps={DEFAULT_COVER_DEMAND_PROPS}
      />
    </>
  );
};
