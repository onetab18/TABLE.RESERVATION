import { useState } from 'react';
import { api } from './api';
import { ErrorMessage, Field, Icon, Modal } from './ui';

function useSubmit() {
  const [state, setState] = useState({});
  async function submit(action) {
    setState({ busy: true });
    try {
      await action();
      setState({});
    } catch (error) {
      setState({ error });
    }
  }
  return { ...state, fields: state.error?.details ?? {}, submit };
}

export function Auth({ mode, setMode, onLogin, onClose }) {
  const [form, set] = useState({});
  const [passwordVisible, setPasswordVisible] = useState(false);
  const { busy, error, fields, submit } = useSubmit();
  const signup = mode === 'register';
  const value = (key, initial = '') => form[key] ?? initial;
  const change = key => event => set({ ...form, [key]: event.target.type === 'checkbox' ? event.target.checked : event.target.value });

  return <Modal title={signup ? 'Регистрация' : 'Вход'} onClose={onClose}>
    <form className="form-stack" onSubmit={event => {
      event.preventDefault();
      const { email, password } = form;
      const body = signup ? { ...form, personal_data_consent: Boolean(form.personal_data_consent) } : { email, password };
      submit(async () => onLogin(await api('/auth/' + mode, { method: 'POST', body })));
    }}>
      {signup && <>
        <Field label="ФИО" error={fields.full_name}><input autoComplete="name" required maxLength={100} value={value('full_name')} onChange={change('full_name')} /></Field>
        <Field label="Телефон" error={fields.phone}><input type="tel" placeholder="+79161234567" autoComplete="tel" required value={value('phone')} onChange={change('phone')} /></Field>
      </>}
      <Field label="Электронная почта" error={fields.email}><input type="email" autoComplete="email" required value={value('email')} onChange={change('email')} /></Field>
      <Field label="Пароль" error={fields.password} action={
        <button type="button" className="password-toggle" aria-label={passwordVisible ? 'Скрыть пароль' : 'Показать пароль'}
          onClick={() => setPasswordVisible(visible => !visible)}>
          <Icon name={passwordVisible ? 'eyeOff' : 'eye'} size={18} />
        </button>
      }>
        <input type={passwordVisible ? 'text' : 'password'} autoComplete={signup ? 'new-password' : 'current-password'}
          required value={value('password')} onChange={change('password')} />
        {signup && <small className="muted">От 8 символов, с буквами и цифрами</small>}
      </Field>
      {signup && <label className="consent"><input type="checkbox" checked={value('personal_data_consent', false)} onChange={change('personal_data_consent')} />
        <span>Я даю согласие на обработку ФИО, телефона и электронной почты для регистрации, оформления и обслуживания бронирований.</span>
        {fields.personal_data_consent && <span className="field-error">{fields.personal_data_consent}</span>}
      </label>}
      <ErrorMessage error={error} />
      <button className="button primary wide" disabled={busy}>{signup ? 'Зарегистрироваться' : 'Войти'}<Icon name="arrow" /></button>
      <button className="text-button centered" type="button" onClick={() => {
        setPasswordVisible(false);
        setMode(signup ? 'login' : 'register');
      }}>{signup ? 'Уже есть аккаунт? Войти' : 'Создать аккаунт'}</button>
    </form>
  </Modal>;
}

export function Profile({ user, onSaved, onLogout }) {
  const [name, setName] = useState(user.full_name);
  const [phone, setPhone] = useState(user.phone);
  const [saved, setSaved] = useState(false);
  const { busy, error, fields, submit } = useSubmit();
  return <section className="narrow">
    <div className="page-heading"><h1>Профиль</h1></div>
    <form className="card padded form-stack" onSubmit={event => {
      event.preventDefault();
      setSaved(false);
      submit(async () => {
        onSaved(await api('/auth/me', { method: 'PATCH', body: { full_name: name, phone } }));
        setSaved(true);
      });
    }}>
      <Field label="ФИО" error={fields.full_name}><input required value={name} onChange={event => setName(event.target.value)} /></Field>
      <Field label="Телефон" error={fields.phone}><input required type="tel" value={phone} onChange={event => setPhone(event.target.value)} /></Field>
      <Field label="Электронная почта"><input type="email" readOnly value={user.email} /></Field>
      {saved && <p className="success-text" role="status">Изменения сохранены</p>}
      <ErrorMessage error={error} />
      <div className="actions"><button className="button primary" disabled={busy}>Сохранить</button><button type="button" className="button secondary" onClick={onLogout}>Выйти</button></div>
    </form>
  </section>;
}
