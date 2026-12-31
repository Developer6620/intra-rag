-- 3 of 3: creates the login the chatbot will use.
-- It can only read, and only the tables listed here. There is no access to salaries.
-- The password is for your own laptop. Change it before using this anywhere else.

CREATE USER IF NOT EXISTS 'chatbot_ro'@'localhost' IDENTIFIED BY 'chatbot_dev_only';
CREATE USER IF NOT EXISTS 'chatbot_ro'@'127.0.0.1' IDENTIFIED BY 'chatbot_dev_only';

GRANT SELECT ON rag_company.departments TO 'chatbot_ro'@'localhost', 'chatbot_ro'@'127.0.0.1';
GRANT SELECT ON rag_company.employees   TO 'chatbot_ro'@'localhost', 'chatbot_ro'@'127.0.0.1';
GRANT SELECT ON rag_company.customers   TO 'chatbot_ro'@'localhost', 'chatbot_ro'@'127.0.0.1';
GRANT SELECT ON rag_company.products    TO 'chatbot_ro'@'localhost', 'chatbot_ro'@'127.0.0.1';
GRANT SELECT ON rag_company.orders      TO 'chatbot_ro'@'localhost', 'chatbot_ro'@'127.0.0.1';
GRANT SELECT ON rag_company.order_items TO 'chatbot_ro'@'localhost', 'chatbot_ro'@'127.0.0.1';
