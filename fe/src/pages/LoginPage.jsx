import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { SSO_LOGIN_URL, ssoStatus } from '../api/authApi'
import FormError from '../components/FormError.jsx'

// App không có tài khoản riêng: mọi người đăng nhập bằng Hicas IAM (SSO).
export default function LoginPage() {
  const [searchParams] = useSearchParams()
  const ssoError = searchParams.get('sso_error')
  const [status, setStatus] = useState({ loading: true, enabled: false })

  useEffect(() => {
    ssoStatus()
      .then(({ data }) => setStatus({ loading: false, enabled: Boolean(data.enabled) }))
      .catch(() => setStatus({ loading: false, enabled: false }))
  }, [])

  return (
    <div className="auth-page">
      <div className="auth-card">
        <h1>Đăng nhập</h1>
        <p className="auth-subtitle">Dùng tài khoản Hicas IAM của công ty</p>

        <FormError message={ssoError ? `Đăng nhập Hicas IAM thất bại: ${ssoError}` : ''} />
        {!status.loading && !status.enabled && (
          <FormError message="Máy chủ chưa cấu hình Hicas IAM (IAM_ISSUER / client secret)." />
        )}

        {status.enabled && (
          <a className="btn-sso" href={SSO_LOGIN_URL}>
            Đăng nhập bằng Hicas IAM
          </a>
        )}
      </div>
    </div>
  )
}
