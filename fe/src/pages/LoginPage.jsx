import { useEffect, useState } from 'react'
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { SSO_LOGIN_URL, ssoStatus } from '../api/authApi'
import FormError from '../components/FormError.jsx'
import PasswordInput from '../components/PasswordInput.jsx'
import { useAuth } from '../context/AuthContext.jsx'

export default function LoginPage() {
  const { loginWithCredentials } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const [form, setForm] = useState({ email: '', password: '' })
  const [error, setError] = useState('')
  const [needsVerify, setNeedsVerify] = useState(false)
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [searchParams] = useSearchParams()
  const ssoError = searchParams.get('sso_error')
  const [ssoEnabled, setSsoEnabled] = useState(false)

  useEffect(() => {
    ssoStatus()
      .then(({ data }) => setSsoEnabled(Boolean(data.enabled)))
      .catch(() => setSsoEnabled(false))
  }, [])

  const handleChange = (e) => setForm({ ...form, [e.target.name]: e.target.value })

  const handleSubmit = async (e) => {
    e.preventDefault()
    setError('')
    setNeedsVerify(false)
    setIsSubmitting(true)
    try {
      await loginWithCredentials(form.email, form.password)
      navigate('/dashboard', { replace: true })
    } catch (err) {
      setError(err.response?.data?.detail || 'Đăng nhập thất bại')
      if (err.response?.status === 403) {
        setNeedsVerify(true)
      }
    } finally {
      setIsSubmitting(false)
    }
  }

  const successMessage = location.state?.justVerified
    ? 'Xác thực email thành công, bạn có thể đăng nhập'
    : location.state?.justReset
      ? 'Đặt lại mật khẩu thành công, vui lòng đăng nhập'
      : ''

  return (
    <div className="auth-page">
      <form className="auth-card" onSubmit={handleSubmit}>
        <h1>Đăng nhập</h1>
        <p className="auth-subtitle">Nhập email và mật khẩu để tiếp tục</p>

        {successMessage && <p className="auth-message">{successMessage}</p>}
        <FormError message={ssoError ? `Đăng nhập Hicas IAM thất bại: ${ssoError}` : ''} />

        {ssoEnabled && (
          <>
            <a className="btn-sso" href={SSO_LOGIN_URL}>
              Đăng nhập bằng Hicas IAM (SSO)
            </a>
            <div className="auth-divider">hoặc dùng email</div>
          </>
        )}

        <FormError message={error} />
        {needsVerify && (
          <p className="auth-message">
            <Link to="/verify-email" state={{ email: form.email }}>
              Bấm vào đây để xác thực email
            </Link>
          </p>
        )}

        <label>Email</label>
        <input type="email" name="email" value={form.email} onChange={handleChange} required />

        <label>Mật khẩu</label>
        <PasswordInput
          name="password"
          value={form.password}
          onChange={handleChange}
          required
          autoComplete="current-password"
        />

        <div className="auth-links-row">
          <Link to="/verify-email">Chưa xác thực email?</Link>
          <Link to="/forgot-password">Quên mật khẩu?</Link>
        </div>

        <button type="submit" disabled={isSubmitting}>
          {isSubmitting ? 'Đang đăng nhập...' : 'Đăng nhập'}
        </button>

        <p className="auth-footer">
          Chưa có tài khoản? <Link to="/register">Đăng ký</Link>
        </p>
      </form>
    </div>
  )
}
