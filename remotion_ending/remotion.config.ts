import { Config } from '@remotion/cli/config';

Config.setVideoImageFormat('jpeg');
Config.setConcurrency(1);
Config.setOverwriteOutput(true);
Config.setChromiumOpenGlRenderer('angle');
Config.setTimeoutInMilliseconds(60000);

