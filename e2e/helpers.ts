import { APIRequestContext, BrowserContext } from '@playwright/test';

/**
 * Provisionne un utilisateur vérifié via l'API (parcours réel :
 * register → dev_code → verify-email) et injecte les cookies de session
 * dans le contexte navigateur. Nécessite APP_ENV=development (dev_code exposé).
 */
export async function provisionSession(
  request: APIRequestContext,
  context: BrowserContext,
  baseURL: string,
): Promise<void> {
  const email = `e2e_${Date.now()}_${Math.random().toString(36).slice(2, 8)}@drainpilot.dev`;
  const password = 'E2ePassw0rd!2026';

  const reg = await request.post(`${baseURL}/api/v1/auth/register`, {
    data: {
      email,
      password,
      full_name: 'E2E Playwright',
      org_name: 'Org E2E',
      billing_plan: 'demo',
      org_type: 'bet',
    },
  });
  if (!reg.ok()) {
    throw new Error(`register a échoué : ${reg.status()} ${await reg.text()}`);
  }
  const regJson = await reg.json();
  const code = regJson.dev_code as string | null;
  if (!code) {
    throw new Error('dev_code absent — APP_ENV=development requis pour les tests e2e');
  }

  const ver = await request.post(`${baseURL}/api/v1/auth/verify-email`, {
    data: { email, code },
  });
  if (!ver.ok()) {
    throw new Error(`verify-email a échoué : ${ver.status()} ${await ver.text()}`);
  }
  const tokens = await ver.json();

  await context.addCookies([
    { name: 'access_token', value: tokens.access_token as string, url: baseURL },
    { name: 'refresh_token', value: tokens.refresh_token as string, url: baseURL },
  ]);
}
