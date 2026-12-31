-- 1 of 3: creates the sample company database and its tables.
-- Safe to run again: it resets only the tables inside rag_company.

CREATE DATABASE IF NOT EXISTS rag_company
  CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE rag_company;

-- Children first, so the foreign keys allow it
DROP TABLE IF EXISTS order_items;
DROP TABLE IF EXISTS orders;
DROP TABLE IF EXISTS salaries;
DROP TABLE IF EXISTS products;
DROP TABLE IF EXISTS customers;
DROP TABLE IF EXISTS employees;
DROP TABLE IF EXISTS departments;

-- The COMMENTs matter: later Gemma reads them to understand each column.

CREATE TABLE departments (
  id   INT AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(50) NOT NULL UNIQUE,
  city VARCHAR(50) NOT NULL
) ENGINE=InnoDB COMMENT='Company departments';

CREATE TABLE employees (
  id            INT AUTO_INCREMENT PRIMARY KEY,
  department_id INT NOT NULL,
  name          VARCHAR(100) NOT NULL,
  job_title     VARCHAR(80) NOT NULL,
  employment    ENUM('full_time','intern') NOT NULL DEFAULT 'full_time',
  hired_on      DATE NOT NULL,
  FOREIGN KEY (department_id) REFERENCES departments(id)
) ENGINE=InnoDB COMMENT='People who work at the company';

CREATE TABLE salaries (
  employee_id INT PRIMARY KEY,
  monthly_pkr DECIMAL(12,2) NOT NULL COMMENT 'Monthly salary in PKR',
  FOREIGN KEY (employee_id) REFERENCES employees(id)
) ENGINE=InnoDB COMMENT='Private: the chatbot user has no access to this table';

CREATE TABLE customers (
  id         INT AUTO_INCREMENT PRIMARY KEY,
  name       VARCHAR(100) NOT NULL,
  city       VARCHAR(50) NOT NULL,
  created_at DATETIME NOT NULL COMMENT 'When the customer signed up'
) ENGINE=InnoDB COMMENT='Businesses that buy from the company';

CREATE TABLE products (
  id        INT AUTO_INCREMENT PRIMARY KEY,
  name      VARCHAR(100) NOT NULL,
  category  VARCHAR(50) NOT NULL,
  price_pkr DECIMAL(12,2) NOT NULL COMMENT 'Current price of one unit in PKR',
  stock     INT NOT NULL COMMENT 'Units available now'
) ENGINE=InnoDB COMMENT='Products the company sells';

CREATE TABLE orders (
  id          INT AUTO_INCREMENT PRIMARY KEY,
  customer_id INT NOT NULL,
  status      ENUM('pending','shipped','delivered','cancelled') NOT NULL,
  total_pkr   DECIMAL(12,2) NOT NULL COMMENT 'Order total in PKR',
  created_at  DATETIME NOT NULL COMMENT 'When the order was placed',
  INDEX (created_at),
  FOREIGN KEY (customer_id) REFERENCES customers(id)
) ENGINE=InnoDB COMMENT='Customer orders. Leave out cancelled orders when adding up sales';

CREATE TABLE order_items (
  id             INT AUTO_INCREMENT PRIMARY KEY,
  order_id       INT NOT NULL,
  product_id     INT NOT NULL,
  quantity       INT NOT NULL,
  unit_price_pkr DECIMAL(12,2) NOT NULL COMMENT 'Price of one unit when ordered, in PKR',
  FOREIGN KEY (order_id) REFERENCES orders(id),
  FOREIGN KEY (product_id) REFERENCES products(id)
) ENGINE=InnoDB COMMENT='Products inside each order';
