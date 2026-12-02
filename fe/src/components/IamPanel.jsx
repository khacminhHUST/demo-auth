import { useCallback, useEffect, useRef, useState } from 'react'
import { ssoContext, ssoEvents, ssoSetProject } from '../api/authApi'

const READ_ONLY_REASON = {
  'project-archived': 'dự án đã lưu trữ',
  'license-grace': 'giấy phép đang trong thời gian gia hạn',
  'license-expired': 'giấy phép đã hết hạn',
}

function formatTime(value) {
  if (!value) return '—'
  const date = typeof value === 'number' ? new Date(value * 1000) : new Date(value)
  return date.toLocaleString('vi-VN')
}

function ClaimsTable({ claims }) {
  const entries = Object.entries(claims || {})
  if (entries.length === 0) return <p className="muted">Không có dữ liệu.</p>
  return (
    <table className="user-table claims-table">
      <tbody>
        {entries.map(([key, value]) => (
          <tr key={key}>
            <th>{key}</th>
            <td>
              <code>
                {['exp', 'iat', 'auth_time', 'nbf'].includes(key)
                  ? `${value} (${formatTime(value)})`
                  : typeof value === 'object'
                    ? JSON.stringify(value)
                    : String(value)}
              </code>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

// Bảng thông tin phiên Hicas IAM: tổ chức, dự án, quyền (permission snapshot) và claims đã kiểm tra.
// Token IAM thật không bao giờ xuống trình duyệt — chỉ claims đã giải mã do backend trả về.
export default function IamPanel({ onPermissionsChanged }) {
  const [ctx, setCtx] = useState(null)
  const [error, setError] = useState('')
  const [isLoading, setIsLoading] = useState(true)
  const [projectInput, setProjectInput] = useState('')
  const [events, setEvents] = useState([])
  const revisionRef = useRef(null)

  const applyContext = useCallback(
    (data) => {
      setCtx(data)
      setProjectInput(data.project_id || '')
      const revision = data.snapshot?.authorizationRevision ?? null
      if (revisionRef.current !== null && revision !== revisionRef.current) onPermissionsChanged?.()
      revisionRef.current = revision
    },
    [onPermissionsChanged],
  )

  const load = useCallback(async () => {
    setError('')
    try {
      const { data } = await ssoContext()
      applyContext(data)
    } catch (err) {
      setError(err.response?.data?.detail || 'Không đọc được thông tin phiên IAM')
    } finally {
      setIsLoading(false)
    }
  }, [applyContext])

  useEffect(() => {
    load()
  }, [load])

  // A7.3: backend đọc feed authorization.context.changed; thấy sự kiện mới hơn snapshot → đọc lại snapshot
  useEffect(() => {
    const timer = setInterval(async () => {
      try {
        const { data } = await ssoEvents()
        setEvents(data.items || [])
        const latest = Math.max(0, ...(data.items || []).map((e) => e.revision || 0))
        if (revisionRef.current !== null && latest > revisionRef.current) load()
      } catch {
        // bỏ qua, lần sau thử lại
      }
    }, 15000)
    return () => clearInterval(timer)
  }, [load])

  const changeProject = async (projectId) => {
    setError('')
    try {
      const { data } = await ssoSetProject(projectId)
      applyContext(data)
      onPermissionsChanged?.()
    } catch (err) {
      setError(err.response?.data?.detail || 'Không đổi được dự án')
    }
  }

  if (isLoading) return <section className="dashboard-section">Đang đọc thông tin Hicas IAM...</section>

  const snapshot = ctx?.snapshot
  const projects = snapshot?.projects || []

  return (
    <section className="dashboard-section iam-panel">
      <div className="iam-panel-header">
        <h2>Phiên Hicas IAM (SSO)</h2>
        <button className="btn-secondary" onClick={load}>
          Đọc lại quyền
        </button>
      </div>
      {error && <p className="form-error">{error}</p>}

      {ctx && (
        <>
          <dl className="iam-facts">
            <dt>Tổ chức</dt>
            <dd>
              {ctx.organization.name || '—'} <code>{ctx.organization.id}</code>
            </dd>
            <dt>Membership</dt>
            <dd>
              <code>{ctx.membership_id || '—'}</code>
            </dd>
            <dt>Dự án đang mở</dt>
            <dd>
              <div className="iam-project-row">
                {projects.length > 0 ? (
                  <select value={projectInput} onChange={(e) => changeProject(e.target.value)}>
                    <option value="">(cấp tổ chức — không chọn dự án)</option>
                    {projects.map((p) => {
                      const id = typeof p === 'string' ? p : p.id
                      const name = typeof p === 'string' ? p : p.name || p.id
                      return (
                        <option key={id} value={id}>
                          {name}
                        </option>
                      )
                    })}
                    {projectInput && !projects.some((p) => (typeof p === 'string' ? p : p.id) === projectInput) && (
                      <option value={projectInput}>{projectInput} (không có trong danh sách)</option>
                    )}
                  </select>
                ) : (
                  <code>{ctx.project_id || '(cấp tổ chức)'}</code>
                )}
              </div>
            </dd>
          </dl>

          <h3>Quyền (permission snapshot)</h3>
          {ctx.snapshot_error && <p className="form-error">{ctx.snapshot_error}</p>}
          {snapshot && (
            <>
              {snapshot.reasonCode && <p className="form-error">IAM: {snapshot.reasonCode}</p>}
              {snapshot.readOnly && (
                <p className="form-error">
                  Dự án chỉ đọc: {READ_ONLY_REASON[snapshot.readOnlyReason] || snapshot.readOnlyReason}
                </p>
              )}
              <dl className="iam-facts">
                <dt>Quyền</dt>
                <dd>
                  {snapshot.permissions?.length ? (
                    snapshot.permissions.map((p) => (
                      <span className="tag" key={p}>
                        {p}
                      </span>
                    ))
                  ) : (
                    <span className="muted">Không có quyền nào của demo-auth</span>
                  )}
                </dd>
                <dt>Vai trò trong dự án</dt>
                <dd>{snapshot.projectRole ? `${snapshot.projectRole.name} (${snapshot.projectRole.key})` : '—'}</dd>
                <dt>Sản phẩm được mở</dt>
                <dd>{snapshot.productAccess?.join(', ') || '—'}</dd>
                <dt>Trạng thái dự án</dt>
                <dd>{snapshot.projectStatus || '—'}</dd>
                <dt>Revision</dt>
                <dd>{snapshot.authorizationRevision ?? '—'}</dd>
              </dl>
            </>
          )}

          <details>
            <summary>Claims access token (aud = API demo-auth) — hết hạn {formatTime(ctx.access_token.expires_at)}</summary>
            <ClaimsTable claims={ctx.access_token.claims} />
          </details>
          <details>
            <summary>Claims ID token</summary>
            <ClaimsTable claims={ctx.id_token_claims} />
          </details>
          <details>
            <summary>Sự kiện thay đổi quyền gần đây ({events.length})</summary>
            {events.length === 0 ? (
              <p className="muted">Chưa có (backend đọc feed context-events mỗi 15 giây).</p>
            ) : (
              <table className="user-table">
                <thead>
                  <tr>
                    <th>Lúc</th>
                    <th>Loại</th>
                    <th>Dự án</th>
                    <th>Revision</th>
                  </tr>
                </thead>
                <tbody>
                  {events.map((e) => (
                    <tr key={e.id}>
                      <td>{formatTime(e.occurredAt)}</td>
                      <td>{e.cause}</td>
                      <td>
                        <code>{e.projectId || '—'}</code>
                      </td>
                      <td>{e.revision}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </details>
        </>
      )}
    </section>
  )
}
