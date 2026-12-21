from django.contrib.auth.decorators import login_required
from django.urls import path, re_path
from . import names, views, teamcomms

app_name = 'monitor_app'

urlpatterns = [
    path('', views.prod_home, name='home'),
    path('prod/', views.prod_home, name='prod_home'),  # alias for backward compat
    path('testbed/', views.testbed_home, name='testbed_home'),
    path('account/', views.account, name='account'),
    path('account/tokens/', views.account_tokens, name='account_tokens'),
    # The person's name: asked for by the name wall, and correctable here.
    path(names.PAGE, views.account_name, name='account_name'),
    path('about/', views.about, name='about'),

    # MCP relay to swf-monitor's MCP endpoint: POST JSON-RPC as the signed-in
    # user or token holder (docs/live-data-access.md, Tokens).
    path('mcp/', views.mcp_proxy, name='mcp'),
    path('mcp/<path:subpath>', views.mcp_proxy, name='mcp_sub'),

    path('teamcomms-auth/introspect/', teamcomms.introspect, name='teamcomms_introspect'),
    path('teamcomms/compose', teamcomms.compose, name='teamcomms_compose'),
    path('teamcomms/browser-csrf', teamcomms.browser_csrf, name='teamcomms_browser_csrf'),
    path('teamcomms/', teamcomms.proxy, name='teamcomms'),
    path('teamcomms/<path:subpath>', teamcomms.proxy, name='teamcomms_sub'),

    # Stage-out sweep ingest: the production sweeper reports the objects it
    # deleted so the gateway's index can retire them (swf-epicprod
    # docs/JOB_REPORTING.md). Token-authenticated, local, never proxied.
    path('api/stageout/sweep-pass/', views.stageout_sweep_pass,
         name='stageout_sweep_pass'),

    # Mattermost slash commands from chat.epic-eic.org: POST only, the
    # per-command token in the body checked by swf-monitor.
    path('api/slash/jev/', views.mattermost_slash, {'command': 'jev'},
         name='slash_jev'),
    path('api/slash/panda/', views.mattermost_slash, {'command': 'panda'},
         name='slash_panda'),

    # epicprod AI pages — proxied from swf-monitor
    re_path(r'^ai/', views.ai_proxy, name='ai_proxy_all'),
    # epicprod Help pages (What's new) and their vote/comment JSON writes
    re_path(r'^help/', views.help_proxy, name='help_proxy_all'),
    re_path(r'^logs/', views.logs_proxy, name='logs_proxy_all'),
    re_path(r'^compute-usage/', views.compute_usage_proxy,
            name='compute_usage_proxy_all'),

    # PanDA Production Monitor — proxied from swf-monitor
    path('panda/activity/', views.panda_activity, name='panda_activity'),

    path('panda/jobs/', views.panda_jobs_list, name='panda_jobs_list'),
    path('panda/jobs/datatable/', views.panda_jobs_datatable_ajax, name='panda_jobs_datatable_ajax'),
    path('panda/jobs/filter-counts/', views.panda_jobs_filter_counts, name='panda_jobs_filter_counts'),
    path('panda/jobs/<int:pandaid>/', views.panda_job_detail, name='panda_job_detail'),
    path('panda/jobs/<int:pandaid>/payload-log/', views.panda_job_payload_log, name='panda_job_payload_log'),

    path('panda/tasks/', views.panda_tasks_list, name='panda_tasks_list'),
    path('panda/tasks/datatable/', views.panda_tasks_datatable_ajax, name='panda_tasks_datatable_ajax'),
    path('panda/tasks/filter-counts/', views.panda_tasks_filter_counts, name='panda_tasks_filter_counts'),
    path('panda/tasks/<int:jeditaskid>/', views.panda_task_detail, name='panda_task_detail'),

    path('panda/errors/', views.panda_errors_list, name='panda_errors_list'),
    path('panda/errors/datatable/', views.panda_errors_datatable_ajax, name='panda_errors_datatable_ajax'),

    path('panda/diagnostics/', views.panda_diagnostics_list, name='panda_diagnostics_list'),
    path('panda/diagnostics/datatable/', views.panda_diagnostics_datatable_ajax, name='panda_diagnostics_datatable_ajax'),

    path('panda/view-text/', views.panda_view_text, name='panda_view_text'),

    # EIC PanDA Queues — proxied from swf-monitor
    path('panda/epic-queues/', views.epic_queues_list, name='epic_queues_list'),
    path('panda/epic-queues/<str:queue_name>/', views.epic_queue_detail, name='epic_queue_detail'),

    # PCS (Physics Configuration System) — all proxied from swf-monitor
    path('pcs/', views.pcs_proxy, name='pcs_hub'),
    path('pcs/catalog/', views.pcs_proxy, name='pcs_catalog'),
    path('pcs/questionnaires/', views.pcs_proxy, name='questionnaires_list'),
    path('pcs/questionnaires/import/', views.pcs_proxy, name='questionnaire_import'),
    path('pcs/questionnaires/<int:pk>/', views.pcs_proxy, name='questionnaire_detail'),
    path('pcs/questionnaires/<int:pk>/matches/', views.pcs_proxy, name='questionnaire_match_add'),
    path('pcs/questionnaires/<int:pk>/matches/<int:task_id>/remove/', views.pcs_proxy, name='questionnaire_match_remove'),
    path('pcs/categories/', views.pcs_proxy, name='pcs_categories_list'),
    path('pcs/categories/create/', views.pcs_proxy, name='pcs_category_create'),

    # Tag compose (2-panel browse + create) — before generic tag routes
    path('pcs/tags/<str:tag_type>/compose/', views.pcs_proxy, name='pcs_tag_compose'),
    path('pcs/tags/<str:tag_type>/param-defs/', views.pcs_proxy, name='pcs_tag_param_defs'),

    # Tags
    path('pcs/tags/<str:tag_type>/', views.pcs_proxy, name='pcs_tags_list'),
    path('pcs/tags/<str:tag_type>/datatable/', views.pcs_proxy, name='pcs_tags_datatable_ajax'),
    path('pcs/tags/<str:tag_type>/<int:tag_number>/datasets/', views.pcs_proxy, name='pcs_tag_datasets'),
    path('pcs/tags/<str:tag_type>/<int:tag_number>/', views.pcs_proxy, name='pcs_tag_detail'),
    path('pcs/tags/<str:tag_type>/<int:tag_number>/edit/', views.pcs_proxy, name='pcs_tag_edit'),
    path('pcs/tags/<str:tag_type>/<int:tag_number>/delete/', views.pcs_proxy, name='pcs_tag_delete'),
    path('pcs/tags/<str:tag_type>/<int:tag_number>/lock/', views.pcs_proxy, name='pcs_tag_lock'),

    # Datasets
    path('pcs/datasets/compose/', views.pcs_proxy, name='pcs_datasets_compose'),
    path('pcs/datasets/', views.pcs_proxy, name='pcs_datasets_list'),
    path('pcs/datasets/datatable/', views.pcs_proxy, name='pcs_datasets_datatable_ajax'),
    path('pcs/datasets/create/', views.pcs_proxy, name='pcs_dataset_create'),
    path('pcs/datasets/<int:pk>/', views.pcs_proxy, name='pcs_dataset_detail'),
    path('pcs/datasets/<int:pk>/add-block/', views.pcs_proxy, name='pcs_dataset_add_block'),

    # Production Configs
    path('pcs/configs/compose/', views.pcs_proxy, name='pcs_prod_configs_compose'),
    path('pcs/configs/', views.pcs_proxy, name='pcs_configs_list'),
    path('pcs/configs/datatable/', views.pcs_proxy, name='pcs_configs_datatable_ajax'),
    path('pcs/configs/create/', views.pcs_proxy, name='pcs_config_create'),
    path('pcs/configs/<int:pk>/', views.pcs_proxy, name='pcs_config_detail'),
    path('pcs/configs/<int:pk>/edit/', views.pcs_proxy, name='pcs_config_edit'),

    # Production Tasks
    path('pcs/tasks/', views.pcs_proxy, name='pcs_tasks_list'),
    path('pcs/tasks/datatable/', views.pcs_proxy, name='pcs_tasks_datatable_ajax'),
    path('pcs/tasks/compose/', views.pcs_proxy, name='pcs_task_compose'),
    path('pcs/tasks/<int:pk>/', views.pcs_proxy, name='pcs_task_detail'),
    path('pcs/tasks/<int:pk>/delete/', views.pcs_proxy, name='pcs_task_delete'),
    path('pcs/tasks/<int:pk>/commands/', views.pcs_proxy, name='pcs_task_commands'),

    # PCS REST API (catch-all proxy for DRF endpoints)
    path('pcs/api/<path:path>', views.pcs_api_proxy, name='pcs_api_proxy'),

    # OpenAPI schema + Swagger UI / Redoc (read-only documentation pages)
    re_path(r'^api/schema/', views.schema_proxy, name='schema_proxy'),
    # PanDA REST API (read-only JSON; catch-all proxy for DRF endpoints)
    path('api/panda/<path:path>', views.panda_api_proxy, name='panda_api_proxy'),

    # Account authority. Both the User admin page and the rights write live in
    # swf-monitor beside the data they manage; neither path falls under the
    # panda/ or pcs/ catch-alls, so each needs its own entry to exist on the
    # external face. See docs/live-data-access.md, Authority for actions.
    path('users/admin/', views.users_admin_proxy, name='users_admin'),
    path('api/user-rights/', views.user_rights_proxy, name='user_rights'),

    # SSE relay — dedicated streaming proxy for live browser push (see SSE_PUSH.md)
    path('api/messages/stream/', views.sse_proxy, name='sse_stream'),

    # Alarms now live in swf-monitor. Keep the old local alarm code present
    # for rollback/reference, but serve these paths through the proxy.
    path('alarms/', views.alarms_proxy, name='alarms_dashboard'),
    re_path(r'^alarms/.+', views.alarms_proxy, name='alarms_proxy_all'),
    path('analysis/', views.analysis_proxy, name='analysis'),
    re_path(r'^analysis/.+', views.analysis_proxy, name='analysis_proxy_all'),

    # Snapper coherent operational state history — proxied from swf-monitor.
    path('snapper/epicprod/report/', views.snapper_proxy,
         name='snapper_report'),
    re_path(r'^snapper/', views.snapper_proxy, name='snapper_proxy_all'),

    # Aggregate SWF system health — destination of the Capcom swf-system tile.
    path('system/', views.system_proxy, name='system'),

    # site-canary site health — proxied from swf-monitor.
    path('canary/', views.canary_proxy, name='canary_page'),
    re_path(r'^canary/.+', views.canary_proxy, name='canary_proxy_all'),

    # Testbed runs and workflow executions — drilldown targets of the
    # Snapper Time history; proxied from swf-monitor.
    path('runs/', views.runs_proxy, name='runs_list'),
    re_path(r'^runs/.+', views.runs_proxy, name='runs_proxy_all'),
    path('workflow-executions/', views.workflow_executions_proxy,
         name='workflow_executions_list'),
    re_path(r'^workflow-executions/.+', views.workflow_executions_proxy,
            name='workflow_executions_proxy_all'),

    # Static assets — proxy from swf-monitor so CSS/JS stays in sync
    path('static/<path:path>', views.static_proxy, name='static_proxy'),

    # Catch-all proxies (LAST, so the explicit routes above win and keep their
    # {% url %} names): any panda/ or pcs/ page not explicitly routed is proxied
    # wholesale, so swf-remote never drifts from swf-monitor's route list as it
    # grows — no per-route maintenance. Authorization is enforced by the monitor
    # per Django user (X-Remote-User). pcs/api/ and panda/view-text/ are matched
    # explicitly above. See ../CLAUDE.md and swf-monitor/docs/SSE_PUSH.md.
    re_path(r'^panda/', views.panda_proxy, name='panda_proxy_all'),
    re_path(r'^pcs/', views.pcs_proxy, name='pcs_proxy_all'),

    # Last: known swf-monitor page trees that are deliberately not
    # proxied get a plain statement that the page lives on the internal
    # monitor, with the direct pandaserver02 URL. Scoped to the
    # monitor's real URL roots — arbitrary junk paths keep the bare 404
    # and never echo an internal URL back to a scanner.
    re_path(r'^(?:workflow|workflows|workflow-definitions|stf-files'
            r'|tf-slices|fastmon-files|namespaces|subscribers|dashboard'
            r'|database|idds-database|panda-database|panda-queues'
            r'|persistent-state|rucio-endpoints|epicprod)(?:/|$)',
            views.internal_only, name='internal_only'),
]
