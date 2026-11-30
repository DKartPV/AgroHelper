CREATE SCHEMA IF NOT EXISTS staging;

CREATE SCHEMA IF NOT EXISTS core;

CREATE SCHEMA IF NOT EXISTS system;

COMMENT ON SCHEMA staging IS
    'Промежуточное хранение исходных данных';

COMMENT ON SCHEMA core IS
    'Проверенные сельскохозяйственные данные';

COMMENT ON SCHEMA system IS
    'Служебные данные и контроль качества';