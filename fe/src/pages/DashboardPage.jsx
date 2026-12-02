import { useCallback, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import ChangePasswordForm from '../components/ChangePasswordForm.jsx'
import IamPanel from '../components/IamPanel.jsx'
import UserList from '../components/UserList.jsx'
import { useAuth } from '../context/AuthContext.jsx'

export default function DashboardPage() {
  const { user, logout } = useAuth()
  const navigate = useNavigate()
  const [showChangePassword, setShowChangePassword] = useState(false)
  // Đổi key = dựng lại danh sách người dùng (hỏi lại IAM) khi quyền / dự án thay đổi
  const [usersKey, setUsersKey] = useState(0)
  const isSso = user?.auth_source === 'iam'

  const handleLogout = async (everywhere = false) => {
    const redirected = await logout({ everywhere })
    if (!redirected) navigate('/login', { replace: true })
  }

  const reloadUsers = useCallback(() => setUsersKey((k) => k + 1), [])

  return (
    <div className="dashboard-page">
      <header className="dashboard-header">
        <div>
          <h1>Xin chào, {user?.full_name}</h1>
          <p className="dashboard-email">
            {user?.email || '(không có email)'} · {isSso ? 'đăng nhập bằng Hicas IAM' : 'tài khoản email'}
          </p>
        </div>
        <div className="dashboard-header-actions">
          {!isSso && (
            <button className="btn-secondary" onClick={() => setShowChangePassword((v) => !v)}>
              Đổi mật khẩu
            </button>
          )}
          {isSso ? (
            <>
              <button
                className="btn-secondary"
                title="Chỉ thoát ứng dụng này; phiên Hicas IAM vẫn còn (mở lại sẽ vào thẳng)"
                onClick={() => handleLogout(false)}
              >
                Đăng xuất ứng dụng
              </button>
              <button
                className="btn-secondary"
                title="Kết thúc phiên Hicas IAM: đăng xuất khỏi mọi ứng dụng dùng SSO"
                onClick={() => handleLogout(true)}
              >
                Đăng xuất toàn bộ (SSO)
              </button>
            </>
          ) : (
            <button className="btn-secondary" onClick={() => handleLogout(false)}>
              Đăng xuất
            </button>
          )}
        </div>
      </header>

      {showChangePassword && <ChangePasswordForm onClose={() => setShowChangePassword(false)} />}

      {isSso && <IamPanel onPermissionsChanged={reloadUsers} />}

      <section className="dashboard-section">
        <h2>Người dùng đã đăng ký</h2>
        {isSso && <p className="muted">Cần quyền demo-auth.user.read — backend hỏi IAM mỗi lần tải danh sách.</p>}
        <UserList key={usersKey} />
      </section>
    </div>
  )
}
