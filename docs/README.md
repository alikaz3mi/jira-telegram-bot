# Documentation Structure

This documentation is organized by features and infrastructure components to make it easier to find information related to specific functionality.

## 📁 Features

### 🔔 [Deadline Notifications](features/deadline-notifications/)
- **deadline-notifier-configuration.md** - Configuration guide for deadline notification system
- **deadline_notifier.md** - Architecture and implementation details

### 👥 [Team Evaluation](features/team-evaluation/)
- **team_evaluation_system.md** - Team evaluation system overview
- **team_evaluation_cli.md** - Command-line interface documentation

### 🤖 [Synth PM](features/synth-pm/)
- **synth_pm_change_detection.md** - Change detection capabilities
- **synth_pm_docker.md** - Docker deployment for Synth PM
- **synth_pm_documentation.md** - General documentation
- **synth_pm_enhanced_features.md** - Enhanced feature descriptions
- **synth_pm_refactoring.md** - Refactoring guidelines

### 🪝 [Webhooks](features/webhooks/)
- **webhook_architecture.md** - Webhook system architecture
- **webhook_integration.md** - Integration patterns and setup

### 🎫 [Channel Ticketing](features/ticketing/)
- **README.md** - Channels, commands, two-step resolve, decision routes, setup

### 📋 [Task Management](features/task-management/)
- **advanced_task_creation_flow.md** - Advanced task creation workflows
- **advance_task_creation_flow_drawio.xml** - Task creation flow diagrams

### 📊 [Reporting & Metrics](features/reporting-metrics/)
- **jira_report_system.md** - JIRA reporting system overview
- **README.md** - Metrics system introduction
- **api_documentation.md** - API documentation for metrics
- **configuration_guide.md** - Configuration instructions
- **deployment_guide.md** - Deployment procedures
- **example_configurations.md** - Example configurations
- **metrics_system_overview.md** - System overview

### 📈 [PO/PM Dashboards](features/po-pm-dashboards/)
- **DASHBOARD_ARCHITECTURE.md** - Complete architecture for Product Owner and Project Manager dashboards combining Jira tasks and Git metrics

## 🏗️ Infrastructure

### 🗄️ [Database](infrastructure/)
- **postgresql-jira-sync.md** - PostgreSQL Jira task synchronization complete guide
- **postgresql-sync-enhancement-plan.md** - Enhancement roadmap and deprecation plan
- **VERIFICATION-REPORT.md** - Deprecation verification and migration status
- **mongodb-architecture-diagrams.md** - MongoDB architecture diagrams
- **mongodb-database-ecosystem.md** - Database ecosystem overview

### 🏛️ [Architecture](infrastructure/architecture/)
- **controller_layer_diagrams.md** - Controller layer diagrams
- **controller_layer_implementation.md** - Controller implementation
- **controller_layer_summary.md** - Controller layer summary
- **daily_report_flow.md** - Daily report flow architecture

### 🔗 [Integration](infrastructure/)
- **cross-service-integration-patterns.md** - Cross-service integration patterns

## 📝 Other Files

- **TODO.txt** - Project TODOs and planned improvements
- **image.png** - Supporting images

## Navigation Tips

- Use the folder structure to quickly locate feature-specific documentation
- Infrastructure docs contain system-wide architectural information
- Each feature folder contains all relevant documentation for that specific capability
- Configuration files are typically found in the main feature folder