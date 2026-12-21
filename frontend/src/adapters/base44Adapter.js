/**
 * Base44 Platform Adapter
 *
 * Isolates Base44 SDK integration from engineering UI components.
 * - Mode `standalone_api` (default local): communicates directly with FastAPI JWT/RBAC.
 * - Mode `base44_hybrid` (production Base44): delegates SSO/admin shell to Base44 SDK
 *   while preserving 100% of geometric/CAD/math processing in the Python FastAPI engine.
 */

export const APP_MODE = import.meta.env.VITE_APP_MODE || 'standalone_api';
export const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || '';

export const base44Adapter = {
  mode: APP_MODE,
  isBase44Managed: APP_MODE === 'base44_hybrid',

  getEngineBaseUrl() {
    return API_BASE_URL;
  },

  getIntegrationInfo() {
    return {
      mode: APP_MODE,
      platform: APP_MODE === 'base44_hybrid' ? 'Base44 Hybrid Enterprise' : 'Standalone API (Base44 Ready)',
      engineProtocol: 'REST / OpenAPI v1 + Async Jobs',
    };
  },
};
