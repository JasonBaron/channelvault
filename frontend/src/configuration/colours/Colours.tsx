import { useUserAccountStore } from '../../stores/UserAccountStore';
import { ColourConstant } from '../../api/actions/updateUserConfig';
import { useUserConfigStore } from '../../stores/UserConfigStore';
import CustomStylesheet from './components/Custom';
import DarkStylesheet from './components/Dark';
import LightStylesheet from './components/Light';
import MatrixStylesheet from './components/Matrix';
import MidnightStylesheet from './components/Midnight';

const Colours = () => {
  const signedIn = useUserAccountStore(s => !!s.userAccount);
  const stored = useUserConfigStore(s => s.userConfig.stylesheet);
  const stylesheet = signedIn
    ? stored
    : (localStorage.getItem('stylesheet') ?? ColourConstant.Midnight);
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
