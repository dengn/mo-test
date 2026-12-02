import { configConnectionName, openConfigDataSource } from './config-datasource';
import { Module } from '@nestjs/common';
import { TypeOrmModule } from '@nestjs/typeorm';
import { SystemConfigEntity } from './config.entity';
import { SystemConfigService } from './config.service';
import { SystemConfigController } from './config.controller';
import { WorldLanguageController } from './world-language.controller';
import { WorldLanguageService } from './world-language.service';

@Module({
  imports: [
    ...(configConnectionName ? [TypeOrmModule.forRootAsync({
      name: configConnectionName,
      useFactory: () => ({ type: 'mysql' as const, url: process.env.ENCLAVE_MATRIXONE_CONFIG_URL }),
      dataSourceFactory: () => openConfigDataSource(process.env.ENCLAVE_MATRIXONE_CONFIG_URL!),
    })] : []),
    TypeOrmModule.forFeature([SystemConfigEntity], configConnectionName),
  ],
  providers: [SystemConfigService, WorldLanguageService],
  controllers: [SystemConfigController, WorldLanguageController],
  exports: [SystemConfigService, WorldLanguageService],
})
export class SystemConfigModule {}
