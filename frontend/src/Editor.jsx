import { useState } from 'react';
import { api, useApi } from './api';
import { FloorMap } from './Hall';
import { ErrorMessage, Field, Loading, Modal } from './ui';

export function Editor() {
  const [revision, refresh] = useState(0);
  const [dialog, open] = useState(null);
  const [selected, select] = useState(null);
  const [state, setState] = useState({});
  const tables = useApi('/tables', { include_inactive: true }, revision);
  const zones = useApi('/zones', { include_inactive: true }, revision);
  const visible = tables.data?.filter(table => table.is_active);
  const inactive = tables.data?.filter(table => !table.is_active);
  const activeTable = visible?.find(table => table.id === selected);
  const activeZones = zones.data?.filter(zone => zone.is_active);

  async function move(table, x, y) {
    select(table.id);
    setState({ busy: true });
    try {
      await api('/tables/' + table.id + '/position', { method: 'PATCH', body: { pos_x: x, pos_y: y } });
      setState({});
      refresh(value => value + 1);
    } catch (error) { setState({ error }); }
  }

  return <section>
    <div className="page-heading"><div><h1>Редактор схемы зала</h1><p>Перетащите столик, чтобы изменить его положение.</p></div></div>
    <div className="hall-grid editor-grid">
      <div className="card map-card">
        <div className="map-header"><h2>Схема зала</h2><button className="button secondary" disabled={!activeZones?.length} onClick={() => open({ type: 'tables' })}>Добавить столик</button></div>
        <Loading state={tables} /><Loading state={zones} />
        {visible && zones.data && <FloorMap data={{ tables: visible, zones: zones.data }} selected={selected}
          onSelect={table => select(table.id)} onMove={state.busy ? undefined : move} canSelect={() => true} />}
        <div className="legend">
          {activeTable && <span>Столик № {activeTable.number} · {activeTable.zone_name}</span>}
          <button className="text-button" disabled={!activeTable} onClick={() => open({ type: 'tables', item: activeTable })}>Изменить столик</button>
          <ErrorMessage error={state.error} />
        </div>
      </div>
      <aside className="card padded">
        <div className="editor-top"><h2>Зоны</h2><button className="button secondary compact" onClick={() => open({ type: 'zones' })}>Добавить зону</button></div>
        <ul className="editor-zones">{zones.data?.map(zone => <li key={zone.id}>
          <button className="text-button" onClick={() => open({ type: 'zones', item: zone })}>{zone.name}</button>
          <small className="muted">{zone.is_active ? 'Активна' : 'Неактивна'}</small>
        </li>)}</ul>
        {!!inactive?.length && <section className="inactive-tables">
          <h2>Неактивные столики</h2>
          <ul className="editor-zones">{inactive.map(item => <li key={item.id}>
            <strong>№ {item.number} · {item.zone_name}</strong>
            <div className="actions">
              <button className="text-button" onClick={() => open({ type: 'tables', item, restore: true })}>Восстановить</button>
              {item.can_delete && <button className="text-button danger" onClick={() => open({ type: 'tables', item, permanent: true })}>Удалить навсегда</button>}
            </div>
            {!item.can_delete && <small className="muted">Удаление недоступно из-за истории бронирований.</small>}
          </li>)}</ul>
        </section>}
      </aside>
    </div>
    {dialog && <EditObject dialog={dialog} zones={zones.data ?? []} tables={tables.data ?? []}
      onClose={() => open(null)} onSaved={() => { open(null); select(null); refresh(value => value + 1); }} />}
  </section>;
}

const tableFields = [
  ['number', 'Номер столика', 1], ['seats', 'Количество мест', 1], ['pos_x', 'Координата X', 0],
  ['pos_y', 'Координата Y', 0], ['width', 'Ширина', 1], ['height', 'Высота', 1],
];
const shapes = { round: 'Круглый', square: 'Квадратный', rect: 'Прямоугольный' };

function EditObject({ dialog, zones, tables, onClose, onSaved }) {
  const { type, item, permanent, restore } = dialog;
  const table = type === 'tables';
  const activeZones = zones.filter(zone => zone.is_active || zone.id === item?.zone_id);
  const [value, set] = useState(() => {
    if (!table) return { name: item?.name ?? '', description: item?.description ?? '', is_active: item?.is_active ?? true };
    const used = new Set(tables.map(t => t.number));
    let number = 1;
    while (used.has(number)) number++;
    return {
      number: item?.number ?? number, zone_id: item?.zone_id ?? activeZones[0]?.id ?? '',
      seats: item?.seats ?? 4, pos_x: item?.pos_x ?? 32, pos_y: item?.pos_y ?? 285,
      width: item?.width ?? 76, height: item?.height ?? 66, shape: item?.shape ?? 'square', is_active: restore || (item?.is_active ?? true),
    };
  });
  const [state, setState] = useState({});
  const [deactivating, setDeactivating] = useState(false);
  const fields = state.error?.details ?? {};
  const name = table ? 'столик' : 'зону';
  const select = key => event => set(old => ({ ...old, [key]: event.target.type === 'checkbox' ? event.target.checked : event.target.value }));
  async function save(event) {
    event.preventDefault();
    setState({ busy: true });
    try {
      const body = { ...value };
      if (!item) delete body.is_active;
      if (table) {
        for (const key of ['zone_id', ...tableFields.map(([key]) => key)]) body[key] = Number(body[key]);
      }
      if (permanent) await api('/tables/' + item.id + '/permanent', { method: 'DELETE' });
      else await api('/' + type + (item ? '/' + item.id : ''),
        deactivating ? { method: 'DELETE' } : { method: item ? 'PUT' : 'POST', body });
      onSaved();
    } catch (error) { setState({ error }); }
  }

  if (permanent) return <Modal title="Удалить столик навсегда?" onClose={onClose}>
    <p>Столик № {item.number} ({item.zone_name}) будет удалён из базы. Отменить это действие нельзя.</p>
    <ErrorMessage error={state.error} />
    <div className="actions">
      <button className="button secondary" disabled={state.busy} onClick={onClose}>Отмена</button>
      <button className="text-button danger" disabled={state.busy} onClick={save}>Подтвердить удаление</button>
    </div>
  </Modal>;

  return <Modal title={(restore ? 'Восстановить ' : item ? 'Изменить ' : 'Добавить ') + name} onClose={onClose}>
    <form className="form-stack" onSubmit={save}>
      {deactivating ? <p>Деактивировать {name} {table ? '№ ' + item.number : '«' + item.name + '»'}?</p> : <>
        {table ? <>
          <div className="two-fields">{tableFields.map(([key, label, min]) => <Field key={key} label={label} error={fields[key]}>
            <input required type="number" min={min} max={key === 'seats' ? 20 : 2147483647}
              value={value[key]} onChange={select(key)} />
          </Field>)}</div>
          <div className="two-fields">
            <Field label="Зона" error={fields.zone_id}><select required value={value.zone_id} onChange={select('zone_id')}>
              {activeZones.map(zone => <option key={zone.id} value={zone.id} disabled={restore && !zone.is_active}>{zone.name}{!zone.is_active && ' (неактивна)'}</option>)}
            </select></Field>
            <Field label="Форма" error={fields.shape}><select value={value.shape} onChange={select('shape')}>
              {Object.entries(shapes).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
            </select></Field>
          </div>
        </> : <>
          <Field label="Название" error={fields.name}><input required value={value.name} maxLength={50} onChange={select('name')} /></Field>
          <Field label="Описание" error={fields.description}><textarea rows={3} value={value.description} onChange={select('description')} /></Field>
        </>}
        {item && !restore && <label className="checkbox"><input type="checkbox" checked={value.is_active} onChange={select('is_active')} /> {table ? 'Активен' : 'Активна'}</label>}
      </>}
      <ErrorMessage error={state.error} />
      <div className="actions">
        <button className="button primary" disabled={state.busy}>{deactivating ? 'Подтвердить деактивацию' : restore ? 'Восстановить' : 'Сохранить'}</button>
        {item?.is_active && <button type="button" className={'text-button ' + (deactivating ? '' : 'danger')} onClick={() => { setDeactivating(!deactivating); setState({}); }}>
          {deactivating ? 'Назад' : 'Деактивировать'}
        </button>}
      </div>
    </form>
  </Modal>;
}
