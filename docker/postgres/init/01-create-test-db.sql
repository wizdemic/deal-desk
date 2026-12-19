-- Runs once, when the dealdesk-pgdata volume is first created.
-- A separate database for pytest, so tests never touch simulation data.
CREATE DATABASE dealdesk_test;
