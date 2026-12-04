import { useEffect, useState } from 'react';

import { api, hasToken, storeToken } from './api';
import { Icon } from './ui';
import { Hall } from './Hall';
import { Auth, Profile } from './Accounts';
import { Bookings, Reviews, Users } from './Lists';
import { Editor } from './Editor';

const allNav = [
  ['hall', 'Схема зала', 'layout'],
  ['reviews', 'Отзывы', 'star'],
  ['my-bookings', 'Мои брони', 'calendar', ['guest']],
  ['staff', 'Панель менеджера', 'calendar', ['manager', 'admin']],
  ['editor', 'Редактор зала', 'layout', ['admin']],
  ['users', 'Пользователи', 'users', ['admin']],
];
const rootRoute = () => window.location.hash.slice(1) || 'hall';

export default function App() {
  const [user, setUser] = useState(null);
  const [ready, setReady] = useState(!hasToken());
  const [route, setRoute] = useState(rootRoute);
  const [auth, setAuth] = useState(null);
  const [flash, setFlash] = useState('');

  function go(to) {
    if (rootRoute() !== to) window.location.hash = to;
    setRoute(to);
  }

  useEffect(() => {
    function onRoute() { setRoute(rootRoute()); }
    function onEnded() { setUser(null); go('hall'); setAuth('login'); }
    window.addEventListener('hashchange', onRoute);
    window.addEventListener('session-ended', onEnded);
    if (hasToken()) api('/auth/me').then(setUser, () => storeToken(null)).finally(() => setReady(true));
    return () => {
      window.removeEventListener('hashchange', onRoute);
      window.removeEventListener('session-ended', onEnded);
    };
  }, []);

  useEffect(() => {
    if (!flash) return;
    const timeout = setTimeout(() => setFlash(''), 6500);
    return () => clearTimeout(timeout);
  }, [flash]);

  const nav = allNav.filter(([, , , roles]) => !roles || roles.includes(user?.role));
  const current = nav.some(([id]) => id === route) || (route === 'profile' && user) ? route : 'hall';
  return <>
    <header className="site-header">
      <div className="header-inner">
        <a className="brand" href="#hall"><img src="/favicon.svg?v=2" alt="" width="43" height="43" /><span>Бронь столика</span></a>
        <nav className="site-nav" aria-label="Главное меню">
          {nav.map(([key, title, icon]) => <a href={'#' + key} key={key} aria-current={current === key ? 'page' : undefined}>
            <Icon name={icon} size={16} />{title}
          </a>)}
        </nav>
        <div className="header-account">
          {user ? <a href="#profile" aria-current={current === 'profile' ? 'page' : undefined} className="button secondary compact"><Icon name="user" size={16} />Профиль</a>
            : <button className="button secondary compact" onClick={() => setAuth('login')}><Icon name="user" size={16} />Войти</button>}
        </div>
      </div>
    </header>
    <main className="site-main">
      {!ready ? <p className="muted" role="status">Загрузка…</p> : <>
        {current === 'hall' && <Hall user={user} onLogin={() => setAuth('login')} onBooked={() => { go('my-bookings'); setFlash('Бронь создана и ожидает подтверждения'); }} />}
        {current === 'reviews' && <Reviews key={user?.role ?? 'visitor'} user={user} />}
        {current === 'my-bookings' && <Bookings key="guest" staff={false} />}
        {current === 'staff' && <Bookings key="staff" staff />}
        {current === 'editor' && <Editor />}
        {current === 'users' && <Users user={user} />}
        {current === 'profile' && <Profile user={user} onSaved={setUser} onLogout={() => { storeToken(null); setUser(null); go('hall'); }} />}
      </>}
    </main>
    <footer className="site-footer"><span>Бронь столика</span><span>Часы работы ресторана 10:00–23:00 по Москве</span></footer>
    {auth && <Auth mode={auth} setMode={setAuth} onClose={() => setAuth(null)} onLogin={data => {
      storeToken(data.access_token);
      setUser(data.user);
      setAuth(null);
    }} />}
    {flash && <p className="toast" role="status">{flash}</p>}
  </>;
}
