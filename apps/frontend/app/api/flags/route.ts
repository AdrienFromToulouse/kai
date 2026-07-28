import { proxyToApi } from '@/lib/api-proxy';

export const runtime = 'nodejs';
export const dynamic = 'force-dynamic';

export async function GET(request: Request): Promise<Response> {
  const product = new URL(request.url).searchParams.get('product');
  return proxyToApi(product ? `/flags?product=${encodeURIComponent(product)}` : '/flags');
}
