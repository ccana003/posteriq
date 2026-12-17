# Windows staging and deployment

For the account integration branch, follow the [account staging checklist](account-integration.md).
Use a separate test Function App, private test storage and staging Static Web App.
Keep production unchanged. The Function ZIP and static frontend are separate packages.

## Download a prepared ZIP for manual Azure deployment

Before merging, open the PR's **Checks** tab and select **Build Azure Functions
deployment ZIP**. Open its workflow run and wait for a successful result. In the
run's **Artifacts** section, download **posteriq-azure-deployment**.

Extract that downloaded artifact ZIP once. It contains **posteriq-api-deploy.zip**.
Upload the inner **posteriq-api-deploy.zip**, still zipped, using the Function App's
manual ZIP deployment option. It has `host.json` at its root and includes tested
Linux/Python 3.12 dependencies. GitHub's **Code → Download ZIP** is a source archive
and should not be uploaded directly as this deployment package.

The build workflow does not deploy to Azure or merge the PR. Manually uploading
to `posteriq-api` updates that app, so use a separate test Function App if you need
to keep production unchanged. A frontend PR preview still uses the API address
configured in its JavaScript; it does not automatically create a test backend.

## Test the Builder and PDF review

Use the packaged staging frontend with its API origin set to the test Function App.
Verify the Microsoft account profile before submitting synthetic material. Test the
guided outline, section approval, article import, layouts, figures, consistency
review, JSON and PNG export, and the PDF mockup editor. Confirm cross-device saves
and account isolation as described in the checklist. A passing health endpoint
alone does not validate live Storage, OpenAI or Document Intelligence.

### Section removal, automatic layout and article figures

The Builder makes Remove section visible in the main section actions
and adds × controls beside each section in the list. Drag into another region,
release and verify the board makes room without overlaps (including unapproved
placeholders). On a full board it may reorder into template slots; check overflow
warnings afterward. Wording, approval and font size do not change during reflow.

With the staging backend in place, run
a new article proposal. Caption-linked raster and vector figures should be selected
as draft figure sections, with source pages and original captions. Verify complete
panels/axes/legends and caption accuracy before approving. Detection is best effort;
manual figure upload and replacement remain available.
