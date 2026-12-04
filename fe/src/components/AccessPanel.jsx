import { useCallback, useEffect, useState } from 'react'
import { myAccess, tryAction } from '../api/userApi'

// Đường dẫn API thử cho từng quyền — mỗi API tự hỏi IAM ở backend
const ACTION_PATH = {
  'demo-auth.dashboard.view': 'dashboard',
  'demo-auth.user.read': 'users',
}

function errorText(err) {
  return err.response?.data?.detail || err.message || 'Lỗi không xác định'
}

export default function AccessPanel() {
  const [access, setAccess] = useState(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [results, setResults] = useState({})
  const [running, setRunning] = useState('')

  const load = useCallback(async () => {
    setLoading(true)
    setError('')
    setResults({})
    try {
      const { data } = await myAccess()
      setAccess(data)
    } catch (err) {
      setError(errorText(err))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    load()
  }, [load])

  const run = async (permission) => {
    setRunning(permission)
    try {
      const { data } = await tryAction(ACTION_PATH[permission])
      setResults((r) => ({ ...r, [permission]: { ok: true, ...data } }))
    } catch (err) {
      setResults((r) => ({
        ...r,
        [permission]: { ok: false, status: err.response?.status, message: errorText(err) },
      }))
    } finally {
      setRunning('')
    }
  }

  return (
    <section className="dashboard-section">
      <div className="iam-panel-header">
        <h2>Quyền của bạn trong Demo Auth</h2>
        <button className="btn-secondary" onClick={load} disabled={loading}>
          {loading ? 'Đang hỏi IAM...' : 'Kiểm tra lại'}
        </button>
      </div>

      {error && <p className="form-error">{error}</p>}

      {access && (
        <>
          <p className="access-role">
            <span>Vai trò hiện tại:</span>
            <strong>{access.role}</strong>
            <span className="muted">
              {access.organization || 'tổ chức?'} · {access.project_id ? `dự án ${access.project_id}` : 'cấp tổ chức'}
            </span>
          </p>
          <p className="muted">
            Bấm "Thử" để gọi API thật. Backend hỏi IAM rồi mới trả dữ liệu; nếu IAM từ chối, backend trả 403. Giao
            diện không tự chặn nút nào.
          </p>

          <table className="user-table access-table">
            <thead>
              <tr>
                <th>Thao tác</th>
                <th>Quyền cần</th>
                <th>IAM trả lời</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {access.actions.map((a) => {
                const result = results[a.permission]
                return (
                  <tr key={a.permission}>
                    <td>
                      {a.label}
                      {result && (
                        <div className="access-result">
                          {result.ok ? (
                            <div className="auth-message">
                              200 OK: {result.message}
                              <dl>
                                {Object.entries(result.data || {}).map(([k, v]) => (
                                  <div key={k} style={{ display: 'contents' }}>
                                    <dt>{k}</dt>
                                    <dd>{String(v)}</dd>
                                  </div>
                                ))}
                              </dl>
                            </div>
                          ) : (
                            <div className="form-error">
                              {result.status || 'Lỗi'}: {result.message}
                            </div>
                          )}
                        </div>
                      )}
                    </td>
                    <td>
                      <code>{a.permission}</code>
                    </td>
                    <td>
                      {a.allowed ? (
                        <span className="badge badge-ok">Được phép</span>
                      ) : (
                        <span className="badge badge-no">Không có quyền ({a.reason})</span>
                      )}
                    </td>
                    <td>
                      <button
                        className="btn-secondary"
                        onClick={() => run(a.permission)}
                        disabled={running === a.permission}
                      >
                        {running === a.permission ? 'Đang gọi...' : 'Thử'}
                      </button>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </>
      )}
    </section>
  )
}
