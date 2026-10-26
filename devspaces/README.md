https://docs.redhat.com/en/documentation/red_hat_openshift_dev_spaces/3.30/install-con_installation_overview

Via Web Console
- Use oc command to login as admin and create project "openshift-devspaces"
- $ oc create namespace openshift-devspaces
- Manually install OpenShift Dev Spaces Operator
- DevWorkspace Operator should be automatically installed as a dependency.
- $ oc create namespace devspaces
- Instantiate in "devspaces"  - Set to allow more than 1 workspaces per user
- $ oc get pods -n devspaces  >> Wait for all pods to be runnint
- Refresh web console or ai dashboard  >> Wait for Dev Spaces link to appear
- OR just open https://devspaces.apps.<cluster-domain>/

Via CLI
- Download dsc CLI

- $ dsc server:delete   >>> Delete if there is previous installation. 
  Use --delete-all option to removes the Dev Workspace Operator and the related resources.

- $ dsc server:deploy --platform openshift
- $ dsc server:status
- $ dsc dashboard:open

- Check for permission if error:
https://docs.redhat.com/en/documentation/red_hat_openshift_dev_spaces/3.30/install-ref_permissions_to_install_devspaces_using_cli#ref_permissions-to-install-devspaces-using-cli_devspaces


Adds to the Dev Spaces dashboard
================================
Apply it with:

oc apply -f devspaces/devspace-catalog-configmap.yaml

The entries then show up under Create Workspace → Samples in the Dev Spaces dashboard. If your cluster isn't using the openshift-devspaces namespace, change namespace first.


