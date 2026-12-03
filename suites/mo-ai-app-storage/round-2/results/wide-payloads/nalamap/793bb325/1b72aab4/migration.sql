ALTER TABLE `osm_tag_embeddings` MODIFY COLUMN `description` MEDIUMTEXT DEFAULT '';
ALTER TABLE `osm_tag_embeddings` MODIFY COLUMN `text` MEDIUMTEXT NOT NULL;
