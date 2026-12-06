# LearnHub LMS Architecture

```mermaid
flowchart TB
  U[Users: Student / Instructor / Admin] --> FE[Responsive Frontend: HTML CSS JavaScript]
  FE --> API[Flask Routes and REST API]
  API --> AUTH[Session Authentication and Role Authorization]
  API --> CM[Course Management]
  API --> EN[Enrollment Management]
  API --> LM[Lessons and Learning Resources]
  API --> PT[Progress Tracking]
  API --> QM[Quiz and Assessment Engine]
  API --> RV[Ratings and Reviews]
  API --> CERT[PDF Certificate Service]
  API --> ADM[Admin and Reporting]
  AUTH --> DB[(SQLite Database)]
  CM --> DB
  EN --> DB
  LM --> DB
  PT --> DB
  QM --> DB
  RV --> DB
  CERT --> DB
  ADM --> DB
```

## Database ER diagram

```mermaid
erDiagram
 USERS ||--o{ COURSES : instructs
 USERS ||--o{ ENROLLMENTS : joins
 COURSES ||--o{ ENROLLMENTS : has
 COURSES ||--o{ LESSONS : contains
 USERS ||--o{ LESSON_PROGRESS : completes
 LESSONS ||--o{ LESSON_PROGRESS : tracks
 COURSES ||--o{ QUIZZES : assesses
 QUIZZES ||--o{ QUESTIONS : contains
 QUIZZES ||--o{ QUIZ_ATTEMPTS : receives
 USERS ||--o{ QUIZ_ATTEMPTS : attempts
 COURSES ||--o{ REVIEWS : receives
 USERS ||--o{ REVIEWS : writes
 COURSES ||--o{ CERTIFICATES : awards
 USERS ||--o{ CERTIFICATES : earns
```

## Request lifecycle
1. Browser sends an HTTP request to a Flask route.
2. Authentication middleware checks the session.
3. Role checks enforce student/instructor/admin permissions.
4. Route validates data and executes database operations.
5. Flask returns JSON or a generated PDF.
6. Frontend JavaScript updates the interface.
