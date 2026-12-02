import { DataSource } from 'typeorm';
import { SystemConfigEntity } from './config.entity';

export const configConnectionName = process.env.ENCLAVE_MATRIXONE_CONFIG_URL ? 'matrixone-world-config' : undefined;

export async function openConfigDataSource(url: string) {
  const dataSource = await new DataSource({
    name: 'matrixone-world-config', type: 'mysql', url, connectorPackage: 'mysql2',
    entities: [SystemConfigEntity], synchronize: false, timezone: 'Z', charset: 'utf8mb4',
  }).initialize();
  try {
    const [{ version }] = await dataSource.query('SELECT VERSION() AS version');
    if (!String(version).toLowerCase().includes('matrixone')) throw new Error('Expected MatrixOne for world configuration');
    await dataSource.query('CREATE TABLE IF NOT EXISTS system_config (`key` VARCHAR(255) PRIMARY KEY, value LONGTEXT NOT NULL, updatedAt DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6))');
    return dataSource;
  } catch (error) {
    await dataSource.destroy();
    throw error;
  }
}
