//! The shipped manifest, validated by the `aoe-plugin-api` crate of the pinned
//! AoE release. Runtime behavior is covered by `tests/contract`.

#[cfg(test)]
mod tests {
    use aoe_plugin_api::{
        agent_integration::{AgentIntegrationContribution, AgentYoloDeclaration},
        ManifestError, PluginManifest,
    };

    fn shipped() -> PluginManifest {
        toml::from_str(include_str!("../../../aoe-plugin.toml"))
            .expect("the manifest must parse against the pinned AoE schema")
    }

    fn grok(manifest: &PluginManifest) -> &AgentIntegrationContribution {
        let [integration] = manifest.agent_integrations.as_slice() else {
            panic!("expected exactly one agent integration");
        };
        integration
    }

    fn rejection(manifest: &PluginManifest) -> Vec<String> {
        match manifest.validate() {
            Err(ManifestError::Invalid(errors)) => errors,
            result => panic!("expected the manifest to be rejected: {result:?}"),
        }
    }

    #[test]
    fn manifest_validates_on_the_pinned_host() {
        let manifest = shipped();
        if let Err(error) = manifest.validate() {
            panic!("the manifest must validate against AoE v1.28.0: {error:?}");
        }
        assert_eq!(manifest.id.as_str(), "agent-of-empires.grok");
    }

    #[test]
    fn launch_is_the_grok_binary_only() {
        let manifest = shipped();
        let grok = grok(&manifest);
        assert_eq!(grok.tool, "grok");
        // `agent` is the same binary under Cursor's name; detection must not use it.
        assert_eq!(grok.command.as_deref(), Some("grok"));
        assert_eq!(grok.display_name.as_deref(), Some("Grok Build"));
        let launch = grok.launch.as_ref().expect("launch declaration");
        assert_eq!(launch.oneshot_flag.as_deref(), Some("-p"));
        assert_eq!(launch.model_flag.as_deref(), Some("--model"));
        assert_eq!(launch.instruction_flag.as_deref(), Some("--rules {}"));
        assert_eq!(
            launch.yolo,
            Some(AgentYoloDeclaration::Flag {
                flag: "--always-approve".into()
            })
        );
        assert!(launch.install_hint.as_deref().is_some_and(|hint| hint.contains("x.ai/cli/install.sh")));
    }

    #[test]
    fn markers_keep_prompts_out_of_grok_dialogs() {
        let manifest = shipped();
        let launch = grok(&manifest).launch.as_ref().unwrap();
        assert_eq!(launch.ready_markers, ["│ ❯"]);
        assert!(launch
            .blocked_markers
            .iter()
            .any(|marker| marker == "Do you trust the contents of this directory?"));
    }

    #[test]
    fn hooks_own_one_file_in_the_grok_hooks_directory() {
        let manifest = shipped();
        let hooks = grok(&manifest).hooks.as_ref().expect("hooks declaration");
        assert_eq!(hooks.settings_rel_path, ".grok/hooks/aoe.json");
        // GROK_HOME holds `hooks/`; AoE would write the file into GROK_HOME itself.
        assert_eq!(hooks.config_dir_env_var, None);
        let statuses: Vec<_> = hooks
            .events
            .iter()
            .filter_map(|event| Some((event.event.as_str(), event.matcher.as_deref(), event.status?)))
            .collect();
        use aoe_plugin_api::agent_integration::AgentHookStatus::*;
        assert_eq!(
            statuses,
            [
                ("UserPromptSubmit", None, Running),
                ("PreToolUse", None, Running),
                ("PostToolUse", None, Running),
                ("Notification", Some("permission_prompt|elicitation_dialog"), Waiting),
                ("Stop", None, Idle),
                ("StopFailure", None, Error),
                ("Notification", Some("idle_prompt"), Idle),
            ]
        );
    }

    #[test]
    fn resume_uses_the_session_id_the_hooks_publish() {
        use aoe_plugin_api::agent_integration::{
            AgentCaptureBackend, AgentCaptureContext, AgentCaptureDeclaration,
            AgentHookIdentityField, AgentResumeDeclaration,
        };
        let manifest = shipped();
        let grok = grok(&manifest);
        let launch = grok.launch.as_ref().unwrap();
        assert_eq!(
            launch.resume,
            Some(AgentResumeDeclaration::Flag {
                flag: "--resume".into()
            })
        );
        assert_eq!(
            launch.capture,
            Some(AgentCaptureDeclaration {
                backend: AgentCaptureBackend::ExtensionSidecar,
                host: AgentCaptureContext::PaneScoped,
                sandbox: AgentCaptureContext::Unsupported,
            })
        );
        let identity: Vec<_> = grok
            .hooks
            .as_ref()
            .unwrap()
            .events
            .iter()
            .filter(|event| event.identity_field == Some(AgentHookIdentityField::SessionId))
            .map(|event| event.event.as_str())
            .collect();
        assert_eq!(identity, ["SessionStart", "UserPromptSubmit"]);
    }

    #[test]
    fn api_33_refuses_the_sidecar_capture() {
        let mut manifest = shipped();
        manifest.api_version = 33;
        let errors = rejection(&manifest);
        assert!(
            errors.iter().any(|error| error.contains("extension_sidecar")),
            "{errors:?}"
        );
    }

    /// Blocked markers are the newest declaration used, so they set the floor.
    #[test]
    fn api_35_refuses_the_blocked_markers() {
        let mut manifest = shipped();
        manifest.api_version = 35;
        let errors = rejection(&manifest);
        assert!(
            errors.iter().any(|error| error.contains("blocked_markers")),
            "{errors:?}"
        );
    }
}
