import { useUserAccountStore } from '../../stores/UserAccountStore';
import { ColourConstant } from '../../api/actions/updateUserConfig';
import { useUserConfigStore } from '../../stores/UserConfigStore';
import CustomStylesheet from './components/Custom';
import DarkStylesheet from './components/Dark';
import LightStylesheet from './components/Light';
import MatrixStylesheet from './components/Matrix';
import MidnightStylesheet from './components/Midnight';

import { useLayoutEffect } from 'react';
import { presets, variables } from '../../functions/themes';
import usePalette from './usePalette';

const Colours = () => {
  const signedIn = useUserAccountStore(s => !!s.userAccount);
  const stored = useUserConfigStore(s => s.userConfig.stylesheet);
  const stylesheet = signedIn
    ? stored
    : (localStorage.getItem('stylesheet') ?? ColourConstant.Midnight);
  const { palette } = usePalette();
  const active = palette ?? presets.get(stylesheet);
  useLayoutEffect(() => {
    if (!active) return;
    const root = document.documentElement.style;
    const entries = Object.entries(variables(active));
    for (const [key, value] of entries) root.setProperty(key, value);
    return () => {
      for (const [key] of entries) root.removeProperty(key);
    };
  }, [active]);
  if (active) return active.scheme === 'dark' ? <DarkStylesheet /> : <LightStylesheet />;
  switch (stylesheet) {
    case ColourConstant.Dark:
      return <DarkStylesheet />;

    case ColourConstant.Matrix:
      return <MatrixStylesheet />;

    case ColourConstant.Midnight:
      return <MidnightStylesheet />;

    case ColourConstant.Light:
      return <LightStylesheet />;

    case ColourConstant.Custom:
      return <CustomStylesheet />;

    default:
      return <DarkStylesheet />;
  }
};

export default Colours;
