import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api';
import { useAuth } from '../context/AuthContext';

export default function VerificationPage() {
  const { user } = useAuth();
  const isStarosta = user?.role === 'STAROSTA';

  const [pendingWorks, setPendingWorks] = useState([]);
  const [pendingMembers, setPendingMembers] = useState([]);
  const [group, setGroup] = useState(null);
  const [scores, setScores] = useState({});
  const [comments, setComments] = useState({});
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);

  const loadData = useCallback(async () => {
    if (!isStarosta) {
      setLoading(false);
      return;
    }
    try {
      setLoading(true);
      const [works, members, grp] = await Promise.all([
        api.getPendingVerifications(),
        api.getGroupMembers('PENDING'),
        api.getMyGroup(),
      ]);
      setPendingWorks(works);
      setPendingMembers(members);
      setGroup(grp);
      setError('');
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, [isStarosta]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  if (!isStarosta) {
    return (
      <section className="card">
        <h2>Старостат и верификация</h2>
        <p className="muted">Этот раздел доступен только старосте учебной группы.</p>
      </section>
    );
  }

  const handleVerify = async (item, decision) => {
    setMessage('');
    setError('');
    try {
      const scoreVal = scores[item.student_task_id];
      await api.verifyStudentTask(item.task_id, item.student_id, {
        status: decision,
        score: scoreVal !== undefined && scoreVal !== '' ? Number(scoreVal) : null,
        verification_comment: comments[item.student_task_id] || null,
      });
      setMessage(
        decision === 'VERIFIED'
          ? `Работа «${item.task_title}» (${item.student_full_name}) отмечена как «Зачтено»`
          : `Работа «${item.task_title}» возвращена на доработку`,
      );
      await loadData();
    } catch (err) {
      setError(err.message);
    }
  };

  const handleApproveMember = async (memberId) => {
    try {
      await api.approveMember(memberId, { subgroup_number: 1 });
      setMessage('Студент подтверждён и добавлен в группу');
      await loadData();
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <div className="dashboard-stack">
      <section className="card">
        <h2>Старостат: верификация сдачи работ («Зачтено»)</h2>
        {group?.invite_code && (
          <p className="muted">
            Группа: <strong>{group.name}</strong> • Инвайт-код для студентов:{' '}
            <code>{group.invite_code}</code>
          </p>
        )}
        {error && <div className="alert error">{error}</div>}
        {message && <div className="alert success">{message}</div>}

        {loading ? (
          <p className="muted">Загрузка очереди проверки...</p>
        ) : pendingWorks.length === 0 ? (
          <p className="muted">Нет работ, ожидающих подтверждения старостой.</p>
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Предмет / Задание</th>
                  <th>Студент</th>
                  <th>Вар.</th>
                  <th>Работа</th>
                  <th>Оценка и комментарий</th>
                  <th>Решение</th>
                </tr>
              </thead>
              <tbody>
                {pendingWorks.map((item) => (
                  <tr key={item.student_task_id}>
                    <td>
                      <span className="pill">{item.subject_short_name}</span>{' '}
                      <Link to={`/tasks/${item.task_id}`}>{item.task_title}</Link>
                    </td>
                    <td>{item.student_full_name}</td>
                    <td>№{item.variant_number ?? '—'}</td>
                    <td>
                      {item.submission_url ? (
                        <a href={item.submission_url} target="_blank" rel="noreferrer">
                          Ссылка
                        </a>
                      ) : (
                        '—'
                      )}
                    </td>
                    <td>
                      <div className="inline-controls">
                        <input
                          type="number"
                          step="0.5"
                          min="0"
                          max={item.max_score || 10}
                          placeholder="Балл"
                          value={scores[item.student_task_id] ?? ''}
                          onChange={(e) =>
                            setScores((p) => ({ ...p, [item.student_task_id]: e.target.value }))
                          }
                          style={{ width: '70px' }}
                        />
                        <input
                          placeholder="Комментарий"
                          value={comments[item.student_task_id] ?? ''}
                          onChange={(e) =>
                            setComments((p) => ({ ...p, [item.student_task_id]: e.target.value }))
                          }
                        />
                      </div>
                    </td>
                    <td>
                      <div className="inline-controls">
                        <button
                          type="button"
                          className="btn small success"
                          onClick={() => handleVerify(item, 'VERIFIED')}
                        >
                          Зачтено
                        </button>
                        <button
                          type="button"
                          className="btn small danger"
                          onClick={() => handleVerify(item, 'REJECTED')}
                        >
                          Отклонить
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {pendingMembers.length > 0 && (
        <section className="card">
          <h3>Заявки студентов на вступление ({pendingMembers.length})</h3>
          <div className="list-stack">
            {pendingMembers.map((m) => (
              <div key={m.id} className="task-row-card">
                <div>
                  <strong>{m.full_name}</strong> <span className="muted">({m.email})</span>
                </div>
                <button
                  type="button"
                  className="btn small primary"
                  onClick={() => handleApproveMember(m.id)}
                >
                  Подтвердить в подгруппу 1
                </button>
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
