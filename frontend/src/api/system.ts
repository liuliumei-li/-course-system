import { http } from './client'

export interface HealthResponse {
  status: 'ok' | 'degraded' | string
  app: string
  version: string
  environment: string
  dependencies: Record<string, string>
  config: {
    llm_model: string
    llm_configured: boolean
    embedding_model: string
    embedding_dim: number
  }
}

export async function fetchHealth(): Promise<HealthResponse> {
  const { data } = await http.get<HealthResponse>('/health')
  return data
}
