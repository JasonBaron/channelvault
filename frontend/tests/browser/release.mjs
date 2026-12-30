export const button = (page, name) => page.getByRole('button', { name, exact: true });
export const send = (route, json, status = 200) => route.fulfill({ json, status });
export function staff(route, url) {
  if (url.pathname === '/api/user/account/')
    return send(route, { id: 1, is_staff: true, groups: [] });
}
