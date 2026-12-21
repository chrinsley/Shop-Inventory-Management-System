# Shop Inventory Management System

A modern full-stack inventory management solution for retail and small-business operations. This project combines a Django REST API backend with a Next.js dashboard frontend to help manage products, suppliers, stock levels, and AI-powered inventory queries.

![Django](https://img.shields.io/badge/Django-6.1.2-092E20?logo=django)
![Next.js](https://img.shields.io/badge/Next.js-16-000000?logo=next.js)
![React](https://img.shields.io/badge/React-19-61DAFB?logo=react)
![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python)
![AI](https://img.shields.io/badge/AI-Assistant-enabled-8B5CF6)

## Overview

The Shop Inventory Management System gives businesses a simple way to track inventory, monitor stock movement, and organize suppliers and product categories from a single dashboard. It is designed for quick deployment, clean API integration, and an intuitive admin-style experience.

## Features

- Product catalog management with category assignment
- Supplier management and contact records
- Inventory tracking with stock increase/decrease operations
- Minimum stock configuration for products
- Dashboard overview with key inventory metrics
- AI-powered assistant for inventory questions using live database context
- REST API backend for easy integration with other tools
- CORS-ready configuration for local and hosted deployment

## Tech Stack

### Backend
- Python
- Django
- Django REST Framework
- PostgreSQL-ready configuration with SQLite fallback for local development
- Redis-backed 30-second cache for AI database context
- AI integrations via Groq / Google GenAI

### Frontend
- Next.js
- React
- TypeScript
- Axios for API requests
- Responsive dashboard UI

## Project Structure

```text
ShopInventoryWebsite/
├── Backend/
│   ├── ShopInventory/
│   ├── config/
│   ├── manage.py
│   ├── db.sqlite3
│   └── requirements.txt
├── Frontend/
│   └── my-app/
│       ├── app/
│       ├── api/
│       ├── components/
│       ├── package.json
│       └── next.config.ts
├── README.md
└── .gitignore
```

## Getting Started

### Prerequisites

- Python 3.12+
- Node.js 20+
- npm or pnpm
- Git

### 1. Clone the repository

```bash
git clone https://github.com/chrinsley/Shop-Inventory-Management-System.git
cd ShopInventoryWebsite
```

### 2. Set up the backend

```bash
cd Backend
python -m venv .venv
```

On Windows PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
```

On macOS/Linux:

```bash
source .venv/bin/activate
```

Install dependencies:

```bash
pip install -r requirements.txt
```

Create a `.env` file inside the `Backend` directory with the following variables:

```env
DJANGO_SECRET_KEY=your-secret-key
DEBUG=true
DATABASE_URL=
REDIS_URL=
_API_KEY=your-ai-api-key
```

Run database migrations:

```bash
python manage.py migrate
```

Start the API server:

```bash
python manage.py runserver
```

The Django API will be available at:

```text
http://127.0.0.1:8000
```

### 3. Set up the frontend

Open a new terminal and run:

```bash
cd Frontend/my-app
npm install
```

Create a `.env.local` file in `Frontend/my-app` if needed:

```env
NEXT_PUBLIC_API_URL=http://127.0.0.1:8000
```

Start the Next.js development server:

```bash
npm run dev
```

The frontend dashboard will be available at:

```text
http://localhost:3000
```

## Main Functional Areas

### Dashboard
A modern overview screen provides a summary of business metrics, including product counts, category counts, and supplier counts.

### Product Management
You can create and manage products with information such as:
- product name
- description
- category
- purchase price
- selling price
- minimum stock threshold

### Inventory Operations
The system supports stock adjustments through dedicated stock update endpoints, allowing the business to increase or decrease available inventory while validating against stock limits.

### Supplier Management
Supplier records can be created and tracked with contact and address details for easier ordering and vendor management.

### AI Inventory Assistant
The application includes an AI chat interface that can answer natural-language questions about inventory records, product stock, categories, and suppliers using live database context.

## API Highlights

The backend exposes REST API endpoints for categories, products, suppliers, and inventory, including AI chat routes.

Examples:

```text
/api/categories/
/api/products/
/api/suppliers/
/api/inventory/
/api/inventory/<id>/update-stock/
/api/ai-conversation/
```

## Deployment Notes

The project is structured for deployment-friendly environments and includes configuration for:
- CORS origins
- Render/Vercel-style host setup
- environment-variable driven settings
- static file handling via WhiteNoise

## Contributing

Contributions are welcome. If you would like to improve the project:

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Open a pull request with a clear explanation of the update

## Project Status

This repository is actively being developed as a practical inventory management system for local and cloud deployment scenarios.

## License

This project does not currently include an explicit license file. If you plan to distribute or reuse it publicly, add an appropriate open-source license before release.
