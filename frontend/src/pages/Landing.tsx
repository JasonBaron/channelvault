import { Navigate, useLocation, useOutletContext } from 'react-router-dom';
import Routes from '../configuration/routes/RouteList';
import type { OutletContextType } from './Base';

export default function Landing() {
  const { startInLibrary } = useOutletContext<OutletContextType>();
  const { search, hash } = useLocation();
  // Preserve existing bookmarks to the library, including page and filter parameters.
  return (
    <Navigate
      replace
      to={{
        pathname: startInLibrary || search || hash ? Routes.Library : Routes.Overview,
        search,
        hash,
      }}
    />
  );
}
