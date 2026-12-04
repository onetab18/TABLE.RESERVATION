CREATE TABLE IF NOT EXISTS roles (
    id serial PRIMARY KEY,
    code varchar(20) UNIQUE NOT NULL,
    name varchar(50) NOT NULL
);
CREATE TABLE IF NOT EXISTS users (
    id serial PRIMARY KEY,
    role_id integer NOT NULL DEFAULT 1 REFERENCES roles(id) ON DELETE RESTRICT,
    full_name varchar(100) NOT NULL,
    phone varchar(20) UNIQUE NOT NULL,
    email varchar(100) UNIQUE NOT NULL,
    password_hash varchar(255) NOT NULL,
    is_blocked boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS zones (
    id serial PRIMARY KEY,
    name varchar(50) UNIQUE NOT NULL,
    description text,
    is_active boolean NOT NULL DEFAULT true
);
CREATE TABLE IF NOT EXISTS restaurant_tables (
    id serial PRIMARY KEY,
    number integer UNIQUE NOT NULL CHECK (number > 0),
    zone_id integer NOT NULL REFERENCES zones(id) ON DELETE RESTRICT,
    seats smallint NOT NULL CHECK (seats BETWEEN 1 AND 20),
    pos_x integer NOT NULL CHECK (pos_x >= 0),
    pos_y integer NOT NULL CHECK (pos_y >= 0),
    width integer NOT NULL CHECK (width > 0),
    height integer NOT NULL CHECK (height > 0),
    shape varchar(10) NOT NULL CHECK (shape IN ('round', 'square', 'rect')),
    is_active boolean NOT NULL DEFAULT true
);
CREATE TABLE IF NOT EXISTS booking_statuses (
    id serial PRIMARY KEY,
    code varchar(20) UNIQUE NOT NULL,
    name varchar(50) NOT NULL
);
CREATE EXTENSION IF NOT EXISTS btree_gist;
CREATE TABLE IF NOT EXISTS bookings (
    id serial PRIMARY KEY,
    user_id integer NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    table_id integer NOT NULL REFERENCES restaurant_tables(id) ON DELETE RESTRICT,
    status_id integer NOT NULL REFERENCES booking_statuses(id) ON DELETE RESTRICT,
    start_time timestamptz NOT NULL,
    end_time timestamptz NOT NULL CHECK (end_time > start_time),
    guests_count smallint NOT NULL CHECK (guests_count >= 1),
    comment varchar(500),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    EXCLUDE USING gist (table_id WITH =, tstzrange(start_time, end_time, '[)') WITH &&)
        WHERE (status_id IN (1, 2))
);
CREATE INDEX IF NOT EXISTS booking_table_interval ON bookings (table_id, start_time, end_time);
CREATE INDEX IF NOT EXISTS booking_user ON bookings (user_id);
CREATE INDEX IF NOT EXISTS booking_start ON bookings (start_time);
CREATE TABLE IF NOT EXISTS booking_status_history (
    id serial PRIMARY KEY,
    booking_id integer NOT NULL REFERENCES bookings(id) ON DELETE CASCADE,
    old_status_id integer REFERENCES booking_statuses(id) ON DELETE RESTRICT,
    new_status_id integer NOT NULL REFERENCES booking_statuses(id) ON DELETE RESTRICT,
    changed_by integer REFERENCES users(id) ON DELETE SET NULL,
    changed_at timestamptz NOT NULL DEFAULT now(),
    comment varchar(255)
);
CREATE INDEX IF NOT EXISTS history_booking ON booking_status_history (booking_id, changed_at);
CREATE TABLE IF NOT EXISTS reviews (
    id serial PRIMARY KEY,
    booking_id integer UNIQUE NOT NULL REFERENCES bookings(id) ON DELETE CASCADE,
    rating smallint NOT NULL CHECK (rating BETWEEN 1 AND 5),
    text varchar(1000),
    is_hidden boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now()
);

INSERT INTO roles (id, code, name) VALUES
    (1, 'guest', 'Гость'), (2, 'manager', 'Менеджер'), (3, 'admin', 'Администратор')
    ON CONFLICT (id) DO NOTHING;
INSERT INTO booking_statuses (id, code, name) VALUES
    (1, 'pending', 'Ожидает'), (2, 'confirmed', 'Подтверждена'),
    (3, 'cancelled', 'Отменена'), (4, 'completed', 'Завершена')
    ON CONFLICT (id) DO NOTHING;

-- Схема начального зала в координатах 1000 × 600.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM zones) THEN
        INSERT INTO zones (name, description) VALUES
            ('У окна', 'Столики вдоль панорамных окон'),
            ('Основной зал', 'Центральная часть зала'),
            ('Терраса', 'Летняя веранда на улице (сезонная, может деактивироваться)'),
            ('VIP', 'Отдельная зона для закрытых мероприятий');
        INSERT INTO restaurant_tables (number, zone_id, seats, pos_x, pos_y, width, height, shape)
        SELECT n, z.id, CASE WHEN n > 18 THEN 8 WHEN n % 3 = 1 THEN 2 WHEN n % 3 = 2 THEN 4 ELSE 6 END,
               CASE WHEN n <= 6 THEN 62 + ((n - 1) % 3) * 144
                    WHEN n <= 12 THEN 556 + ((n - 7) % 3) * 140
                    WHEN n <= 18 THEN 62 + ((n - 13) % 3) * 144
                    ELSE 555 + ((n - 19) % 2) * 192 END,
               CASE WHEN n <= 6 THEN 79 + ((n - 1) / 3) * 102
                    WHEN n <= 12 THEN 79 + ((n - 7) / 3) * 102
                    WHEN n <= 18 THEN 366 + ((n - 13) / 3) * 102
                    ELSE 366 + ((n - 19) / 2) * 102 END,
               CASE WHEN n > 18 THEN 124 WHEN n % 3 = 0 THEN 100 ELSE 76 END,
               66,
               CASE WHEN n % 3 = 1 AND n <= 18 THEN 'round'
                    WHEN n % 3 = 2 AND n <= 18 THEN 'square' ELSE 'rect' END
        FROM generate_series(1, 22) AS numbers(n)
        JOIN zones z ON z.name = CASE
            WHEN n <= 6 THEN 'У окна' WHEN n <= 12 THEN 'Основной зал'
            WHEN n <= 18 THEN 'Терраса' ELSE 'VIP' END;
    END IF;
END $$;
