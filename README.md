# 🛒 Campuzon Backend

> A secure, scalable e-commerce platform built for campus communities in Ghana.

[![Python](https://img.shields.io/badge/Python-3.10+-blue.svg)](https://www.python.org/)
[![Flask](https://img.shields.io/badge/Flask-3.0-green.svg)](https://flask.palletsprojects.com/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-15+-blue.svg)](https://www.postgresql.org/)
[![License](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

---

## 📋 Table of Contents

- [Overview](#-overview)
- [Features](#-features)
- [Tech Stack](#-tech-stack)
- [Project Structure](#-project-structure)
- [Getting Started](#-getting-started)
- [Environment Variables](#-environment-variables)
- [Running the Application](#-running-the-application)
- [API Documentation](#-api-documentation)
- [Database Schema](#-database-schema)
- [Testing](#-testing)
- [Deployment](#-deployment)

---

## 🎯 Overview

Campuzon is a campus-focused e-commerce platform that connects student sellers with buyers within Ghanaian universities. The platform features:

- **Buyer Protection**: Escrow-based payment system that holds funds until delivery is confirmed
- **Seller Wallet**: Accumulated earnings with on-demand withdrawals (like betting platforms)
- **Multi-Payment Support**: Paystack integration for cards, Mobile Money (MTN, Vodafone, AirtelTigo), and bank transfers
- **Real-time Chat**: WebSocket-powered messaging between buyers and sellers
- **AI Auto-Responder**: Optional AI-powered chat responses for stores (Feature update...)

---

## ✨ Features

### For Buyers
- 🔍 Browse and search products by category, institution, or keywords
- 🛒 Secure checkout with escrow protection
- 💬 Real-time chat with sellers
- ⭐ Rate and review products/stores
- 📱 Mobile-first design

### For Sellers
- 🏪 Create and manage store profiles
- 📦 Product listing with images and categories
- 💰 **Wallet System** - Earnings accumulate and withdraw anytime
- 📊 Analytics dashboard with sales insights
- 🔔 Order notifications via SMS (MTN API)
- 🤖 AI-powered auto-responder

### For Platform
- 👮 Admin dashboard for moderation
- 💵 10% platform fee (5% buyer + 5% seller)
- 🔒 Dispute resolution system
- 📈 Revenue tracking and analytics
- 🏫 Multi-institution support

---

## 🛠 Tech Stack

| Category | Technology |
|----------|------------|
| **Framework** | Flask 3.0 |
| **Database** | PostgreSQL (Neon) |
| **ORM** | SQLAlchemy + Flask-SQLAlchemy |
| **Authentication** | JWT (PyJWT) |
| **Payments** | Paystack API |
| **SMS** | MTN SMS API |
| **Email** | Brevo SMTP |
| **File Upload** | ImgHippo API |
| **Caching** | Flask-Caching |
| **WebSocket** | Flask-SocketIO |
| **WSGI** | Gunicorn |

---

## 📁 Project Structure

```
backend/
├── app.py                 # Application factory & entry point
├── wsgi.py                # WSGI entry point for production
├── requirements.txt       # Python dependencies
│
├── docs/                  # Documentation
│   ├── API_DOCUMENTATION.md
│   └── FRONTEND_API_DOCUMENTATION.md
│
├── functions/             # Business logic layer
│   ├── admin/             # Admin operations
│   ├── custom/            # Shared operations
│   │   ├── escrow_management.py
│   │   ├── order_processing.py
│   │   └── payment_processing.py
│   └── store/             # Store operations
│       ├── order_fulfillment.py
│       ├── payout_processing.py
│       └── product_management.py
│
├── helpers/               # Utility modules
│   ├── custom/
│   │   ├── email_service.py
│   │   ├── file_upload.py
│   │   ├── notification_service.py
│   │   ├── payment_service.py    # Paystack integration
│   │   ├── sms_service.py        # MTN SMS API
│   │   ├── utils.py
│   │   └── wallet_service.py     # Wallet operations
│   └── extensions/
│       ├── cache.py
│       ├── database.py
│       └── websocket.py
│
├── models/                # SQLAlchemy models
│   ├── admin.py           # Admin model
│   ├── chat.py            # Chat/Message models
│   ├── operations.py      # Product, Order, Escrow, Wallet
│   ├── store.py           # Store, Account, Subscription
│   └── users.py           # User, Institution, Hall
│
├── routes/                # API endpoints
│   ├── admin/             # Admin routes (/api/v1/admin/*)
│   ├── custom/            # User routes (/api/v1/*)
│   ├── public/            # Public routes (/api/v1/*)
│   └── store/             # Store routes (/api/v1/store/*)
│
├── security/              # Auth & security
│   └── auth.py            # JWT decorators & validation
│
├── settings/              # Configuration
│   └── config.py          # App configuration
│
├── messages/              # Response messages
│   ├── responses.py
│   └── errors/
│
├── logs/                  # Application logs
└── env/                   # Environment files
    └── .env               # Environment variables
```

---

## 🚀 Getting Started

### Prerequisites

- Python 3.10+
- PostgreSQL 15+ (or Neon account)
- Paystack account (Ghana)
- MTN SMS API credentials
- ImgHippo API key

### Installation

1. **Clone the repository**
   ```bash
   git clone https://github.com/yourusername/campuzon.git
   cd campuzon/backend
   ```

2. **Create virtual environment**
   ```bash
   python -m venv venv
   
   # Windows
   venv\Scripts\activate
   
   # macOS/Linux
   source venv/bin/activate
   ```

3. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

4. **Set up environment variables**
   ```bash
   cp env/.env.example env/.env
   # Edit env/.env with your credentials
   ```

5. **Initialize database**
   ```bash
   python -c "from app import create_app; app = create_app(); app.app_context().push(); from helpers.extensions.database import db; db.create_all()"
   ```

---

## 🔐 Environment Variables

Create a `.env` file in the `env/` directory:

```env
# Application
FLASK_ENV=development
SECRET_KEY=your-super-secret-key-min-32-chars

# Database (PostgreSQL)
DATABASE_URL=postgresql://user:password@host:5432/database?sslmode=require

# Redis (optional, for caching)
REDIS_URL=redis://localhost:6379/0

# JWT
JWT_SECRET_KEY=your-jwt-secret-key

# Email (Brevo SMTP)
MAIL_SERVER=smtp-relay.brevo.com
MAIL_PORT=587
MAIL_USERNAME=your-smtp-username
MAIL_PASSWORD=your-smtp-password
MAIL_DEFAULT_SENDER=noreply@campuzon.com

# Paystack (Ghana)
PAYSTACK_SECRET_KEY=sk_test_xxxxx
PAYSTACK_PUBLIC_KEY=pk_test_xxxxx

# MTN SMS API
SMS_ENABLED=true
MTN_SMS_CLIENT_ID=your-client-id
MTN_SMS_CLIENT_SECRET=your-client-secret
MTN_SMS_API_URL=https://api.mtn.com/v1/sms
MTN_SMS_TOKEN_URL=https://api.mtn.com/oauth/token
MTN_SMS_SENDER_ID=CAMPUZON

# Image Upload (ImgHippo)
IMGHIPPO_API_KEY=your-api-key
```

---

## ▶️ Running the Application

### Development (All Platforms)
```bash
cd backend
python app.py
```
Server runs at `http://localhost:5000`

### Windows Development
```powershell
# Using waitress (Windows-compatible WSGI server)
pip install waitress
waitress-serve --port=5000 wsgi:app
```

### Production (Linux/macOS - Gunicorn)
> ⚠️ **Note:** Gunicorn does NOT work on Windows. Use Waitress or deploy to Linux.

```bash
# Standard
gunicorn -w 4 -b 0.0.0.0:5000 wsgi:app

# With WebSocket support
gunicorn -w 1 -k eventlet -b 0.0.0.0:5000 wsgi:app
```

### Production (Windows - Waitress)
```powershell
pip install waitress
waitress-serve --threads=4 --port=5000 wsgi:app
```

---

## 📖 API Documentation

### Base URL
- Development: `http://localhost:5000`
- Production: `https://api.campuzon.com`

### Endpoints Overview

| Module | Prefix | Description |
|--------|--------|-------------|
| **Auth** | `/api/v1/auth` | Registration, login, password reset |
| **Products** | `/api/v1/products` | Browse and search products |
| **Stores** | `/api/v1/stores` | Browse stores |
| **Orders** | `/api/v1/orders` | User order management |
| **Wishlist** | `/api/v1/wishlist` | User wishlist |
| **Chat** | `/api/v1/chat` | Real-time messaging |
| **Store** | `/api/v1/store/*` | Store owner operations |
| **Admin** | `/api/v1/admin/*` | Platform administration |

### Quick Examples

**Register User**
```bash
curl -X POST http://localhost:5000/api/v1/auth/register \
  -H "Content-Type: application/json" \
  -d '{
    "firstName": "Kofi",
    "lastName": "Mensah",
    "email": "kofi@ug.edu.gh",
    "phoneNumber": "0241234567",
    "password": "SecurePass123!"
  }'
```

**Get Products**
```bash
curl http://localhost:5000/api/v1/products?category=fashion&page=1
```

**Create Order (Authenticated)**
```bash
curl -X POST http://localhost:5000/api/v1/orders \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "items": [{"productID": "uuid", "quantity": 2}],
    "deliveryMethod": "pickup"
  }'
```

📚 **Full documentation**: [docs/API_DOCUMENTATION.md](docs/API_DOCUMENTATION.md)

---

## 🗄 Database Schema

### Core Tables

| Table | Description |
|-------|-------------|
| `users` | Platform users (buyers/sellers) |
| `institutions` | Universities/Colleges |
| `halls` | Hostels within institutions |
| `stores` | Seller stores |
| `products` | Product listings |
| `orders` | Customer orders |
| `order_items` | Order line items |
| `transactions` | Payment transactions |
| `escrows` | Buyer protection escrow |
| `wallets` | Seller wallet balances |
| `wallet_transactions` | Wallet activity log |
| `accounts` | Payout accounts (MoMo/Bank) |
| `reviews` | Product/store reviews |
| `disputes` | Order disputes |
| `notifications` | User notifications |

### Key Relationships
```
User ──< Order ──< OrderItem >── Product
  │                    │
  └──> Store ──< Escrow ──> Wallet
         │
         └──< Account (MoMo/Bank)
```

---

## 🧪 Testing

```bash
# Run all tests
pytest

# Run with coverage
pytest --cov=. --cov-report=html

# Run specific test file
pytest tests/test_orders.py -v
```

### Test Routes
```bash
# Health check
curl http://localhost:5000/health

# API info
curl http://localhost:5000/api/v1
```

---

## 🚢 Deployment

### Railway / Render

1. Connect GitHub repository
2. Set environment variables
3. Set build command: `pip install -r requirements.txt`
4. Set start command: `gunicorn wsgi:app`

### Docker

```dockerfile
FROM python:3.11-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .
EXPOSE 5000

CMD ["gunicorn", "-w", "4", "-b", "0.0.0.0:5000", "wsgi:app"]
```

```bash
docker build -t campuzon-backend .
docker run -p 5000:5000 --env-file env/.env campuzon-backend
```

---

## 📊 Platform Fees

| Fee Type | Rate | Description |
|----------|------|-------------|
| Buyer Fee | 5% | Added to order total |
| Seller Commission | 5% | Deducted from seller earnings |
| **Total Platform Fee** | **10%** | Split between buyer and seller |

---

## 🔒 Security Features

- ✅ JWT-based authentication with refresh tokens
- ✅ Password hashing with bcrypt
- ✅ Rate limiting on sensitive endpoints
- ✅ Input validation and sanitization
- ✅ SQL injection protection (SQLAlchemy ORM)
- ✅ CORS configuration
- ✅ Escrow-based payment protection
- ✅ Phone number verification for payouts

---

## 🤝 Contributing

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/amazing-feature`)
3. Commit changes (`git commit -m 'Add amazing feature'`)
4. Push to branch (`git push origin feature/amazing-feature`)
5. Open a Pull Request

---

## 📄 License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

---

## 👥 Team

Built with ❤️ for Ghanaian campus communities.

---

## 📞 Support

- 📧 Email: support@campuzon.com
- 📱 WhatsApp: +233 XX XXX XXXX
- 🐛 Issues: [GitHub Issues](https://github.com/yourusername/campuzon/issues)

---

*Last updated: December 30, 2025*
