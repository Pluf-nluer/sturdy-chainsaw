-- SPDX-License-Identifier: AGPL-3.0-only
-- Runs once on a NEW postgres volume. cxtra owns cxtra; Saleor owns saleor logically.
-- Local development shares the cluster owner; split credentials in production.
CREATE DATABASE saleor;
