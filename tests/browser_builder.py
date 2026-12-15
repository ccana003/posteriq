"""Real-browser builder workflow checks with deterministic AI responses; no Azure credentials."""
import json
import base64
import shutil
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pymupdf
from playwright.sync_api import sync_playwright
from browser_session import signed_in


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def main():
    frontend = Path(__file__).resolve().parents[1] / 'frontend'
    server = ThreadingHTTPServer(('127.0.0.1', 0), partial(QuietHandler, directory=str(frontend)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    captured = []
    try:
        with sync_playwright() as playwright:
            options = {'headless': True}
            if shutil.which('chromium'):
                options.update(executable_path=shutil.which('chromium'), args=['--no-sandbox'])
            browser = playwright.chromium.launch(**options)
            page = browser.new_page(viewport={'width':1440,'height':1100},accept_downloads=True)
            signed_in(page)
            errors = []
            page.on('pageerror',lambda error:errors.append(str(error)))
            page.on('dialog',lambda dialog:dialog.accept())
            def ai(route):
                assert route.request.headers["authorization"] == "Bearer fixture-token"
                action=route.request.url.rsplit('/',1)[-1]
                if action=='article':
                    route.fulfill(json={'title':'Article title','authors':'Article authors','affiliations':'Article institute','citation':'Article citation','source_filename':'paper.pdf','page_count':2,
                        'sections':[{'title':'Article findings','purpose':'Report the supported observation','text':'Enrollment: 120 participants.','notes':'The study enrolled 120 participants.','source_filename':'paper.pdf','source_excerpts':[{'page':2,'block_id':'p2-b1','text':'The study enrolled 120 participants.'}]}], 'figures':[{'id':'figure-1','page':2,'label':'Figure 1 · PDF page 2','caption':'Figure 1. Observed response.','imageData':'data:image/png;base64,'+base64.b64encode(png).decode(),'recommended':True}], 'questions':[], 'limitations':['Verify scientific meaning.']})
                    return
                payload=route.request.post_data_json
                captured.append((route.request.url,payload))
                if action=='plan':
                    result={'sections':[{'id':'section-1','title':'Background','purpose':'Explain the problem.','question':'What problem does your study address?','requirement_level':'recommended','sources':[]}, {'id':'section-2','title':'Conclusion','purpose':'State the takeaway.','question':'What is the supported takeaway?','requirement_level':'recommended','sources':[]}], 'notes':['Fixture guidance is a suggested starting point.'],'guidance_available':False}
                elif action=='draft':
                    result={'text':'• Enrollment was 120 participants.\n• Estimates remain uncertain.','questions':[],'editorial_notes':['Shortened the narrative without changing the supplied values.']}
                else:
                    result={'overview':'Purpose and findings agree.','strengths':['The figure has a caption.'],'findings':[{'section_ids':['section-2'],'issue':'Repeated statement','evidence':'Enrollment was 120 participants.','recommendation':'Focus the conclusion on uncertainty.','suggested_text':'Estimates remain uncertain.','source_reference_ids':[]}],'questions':[],'limitations':['Author review remains necessary.']}
                route.fulfill(json=result)
            page.route('**/api/builder/*',ai)
            page.goto(f'http://127.0.0.1:{server.server_port}/builder.html')
            page.wait_for_function('document.getElementById("saveStatus").textContent.trim() === "Drafts save on this browser and device"')
            page.locator('#posterTitle').fill('A source-grounded poster')
            page.locator('#posterAuthors').fill('Research Team')
            page.locator('#posterAffiliations').fill('University')
            page.locator('#posterAudience').fill('Clinical researchers')
            page.locator('#planPoster').click()
            page.locator('#draftSection').click()
            assert 'Add source notes above first' in page.locator('#draftStatus').inner_text()
            assert not any(url.endswith('/draft') for url,_ in captured)
            page.locator('#sectionNotes').fill('Enrollment was 120 participants. Estimates remain uncertain.')
            placeholder=page.locator('#builderCanvas').evaluate('canvas=>canvas.toDataURL()')
            page.locator('#draftSection').click()
            page.wait_for_function('document.getElementById("sectionText").value.includes("120")')
            assert 'Draft —' in page.locator('#approvalStatus').inner_text()
            assert page.locator('#builderCanvas').evaluate('canvas=>canvas.toDataURL()')==placeholder
            page.locator('#approveSection').click()
            assert page.locator('#builderCanvas').evaluate('canvas=>canvas.toDataURL()')!=placeholder
            assert 'Approved and placed' in page.locator('#approvalStatus').inner_text()
            page.locator('#nextSection').click()
            page.locator('#sectionNotes').fill('Enrollment was 120 participants. Estimates remain uncertain.')
            page.locator('#draftSection').click()
            page.wait_for_function('document.getElementById("sectionText").value.includes("120")')
            page.locator('#approveSection').click()
            assert 'not approved' not in page.locator('#layoutWarnings').inner_text()
            # Templates rearrange approved content, never rewrite it.
            page.locator('#builderTemplate').select_option('ctsi-2')
            assert 'Approved and placed' in page.locator('#approvalStatus').inner_text()
            assert '120' in page.locator('#sectionText').input_value()
            page.locator('#compareTemplates').click()
            assert page.locator('#templateOptions canvas').count()==7
            page.locator('#closeTemplateDialog').click()
            # Drag the actual canvas overlay and verify the saved normalized geometry changes.
            handle=page.locator('[data-section-id="section-2"]')
            handle.scroll_into_view_if_needed()
            before=handle.bounding_box()
            page.mouse.move(before['x']+25,before['y']+25)
            page.mouse.down();page.mouse.move(before['x']+65,before['y']+45,steps=8);page.mouse.up()
            after=page.locator('[data-section-id="section-2"]').bounding_box()
            assert abs(after['x']-before['x'])+abs(after['y']-before['y'])>2
            assert page.evaluate('''() => {
                const r=Array.from(document.querySelectorAll('.builder-section-handle')).map(e=>e.getBoundingClientRect());
                return r.every((a,i)=>r.slice(i+1).every(b=>Math.min(a.right,b.right)-Math.max(a.left,b.left)<1 || Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top)<1));
            }''')
            # Resize the selected canvas region without invalidating approved wording.
            handle=page.locator('[data-section-id="section-2"]')
            corner=handle.locator('.resize-handle');corner.scroll_into_view_if_needed()
            size_before=handle.bounding_box()['width'];bounds=corner.bounding_box()
            page.mouse.move(bounds['x']+5,bounds['y']+5);page.mouse.down()
            page.mouse.move(bounds['x']+30,bounds['y']+20,steps=6);page.mouse.up()
            assert page.locator('[data-section-id="section-2"]').bounding_box()['width']>size_before or 'template slots' in page.locator('#builderMessage').inner_text()
            assert 'Approved and placed' in page.locator('#approvalStatus').inner_text()
            # Figure upload, description, caption and approval.
            page.locator('#addFigure').click()
            image_doc=pymupdf.open();image_page=image_doc.new_page(width=300,height=180)
            image_page.draw_rect(pymupdf.Rect(25,25,150,140),fill=(0,.5,.6))
            image_page.insert_text((30,165),'Observed response')
            png=image_page.get_pixmap().tobytes('png');image_doc.close()
            page.locator('#figureFile').set_input_files({'name':'figure.png','mimeType':'image/png','buffer':png})
            page.wait_for_function('document.getElementById("builderMessage").textContent.startsWith("Figure added.")')
            page.locator('#figureDescription').fill('A diagram representing the supplied observations.')
            page.locator('#figureCaption').fill('Observed response in the supplied study.')
            page.locator('#approveSection').click()
            # Figure names stay in the editor while headings default off on the poster.
            assert not page.locator('#showFigureTitle').is_checked()
            hidden_title=page.locator('#builderCanvas').evaluate('c=>c.toDataURL()')
            page.locator('#showFigureTitle').check()
            assert page.locator('#builderCanvas').evaluate('c=>c.toDataURL()')!=hidden_title
            assert 'Approved and placed' in page.locator('#approvalStatus').inner_text()
            page.locator('#showFigureTitle').uncheck()
            page.locator('#figureSizing').select_option('crop')
            assert 'crop mode' in page.locator('#layoutWarnings').inner_text()
            page.locator('#figureSizing').select_option('stretch')
            assert 'stretch mode' in page.locator('#layoutWarnings').inner_text()
            page.locator('#fitFigure').click()
            assert page.locator('#figureSizing').input_value()=='proportional'
            assert 'crop mode' not in page.locator('#layoutWarnings').inner_text()
            # Save/restore includes approvals and the embedded figure.
            with page.expect_download() as download:
                page.locator('#backupDraft').click()
            backup=json.loads(Path(download.value.path()).read_text())
            assert all(s['approved'] for s in backup['sections'])
            figure=next(s for s in backup['sections'] if s['kind']=='figure')
            assert figure['imageData'].startswith('data:image/png;base64,')
            assert figure['image_sizing']=='proportional' and not figure['show_title']
            image_width=figure['rect']['w']*1200-8
            outer_height=figure['rect']['h']*1200*backup['height_in']/backup['width_in']
            assert abs(outer_height-image_width*.6)<60  # 300x180 source image plus a short caption.
            page.wait_for_function('document.getElementById("saveStatus").textContent.startsWith("Saved")')
            page.reload()
            page.get_by_text('Draft restored from this device',exact=True).wait_for()
            assert page.locator('#sectionSteps li').count()==3
            # A response generated from stale notes must not overwrite new author edits.
            held=[]
            def hold(route): held.append(route)
            page.route('**/api/builder/draft',hold)
            original_text=page.locator('#sectionText').input_value()
            page.locator('#sectionNotes').fill('Enrollment was 120 participants. Estimates remain uncertain.')
            page.locator('#draftSection').click()
            page.wait_for_timeout(100)
            assert held
            assert page.locator('#draftSection').inner_text()=='Drafting…'
            assert page.locator('#draftSection').is_disabled()
            assert 'Please wait' in page.locator('#draftStatus').inner_text()
            page.locator('#sectionNotes').fill('Enrollment was 120 participants. Estimates remain uncertain. Updated source notes.')
            held[0].fulfill(json={'text':'STALE RESPONSE','questions':[],'editorial_notes':[]})
            page.wait_for_function('document.getElementById("builderMessage").textContent.includes("response was not applied")')
            assert page.locator('#sectionText').input_value()==original_text
            assert 'response was not applied' in page.locator('#draftStatus').inner_text()
            assert page.locator('#draftSection').inner_text()=='Draft concise poster text'
            assert not page.locator('#draftSection').is_disabled()
            page.unroute('**/api/builder/draft',hold)
            page.locator('#approveSection').click()
            # A backend that has not been deployed leaves the poster intact.
            def absent(route): route.fulfill(status=404,json={'error':'Not found'})
            page.route('**/api/builder/review',absent)
            page.locator('#checkPoster').click()
            page.wait_for_function('document.getElementById("builderMessage").textContent.includes("not deployed yet")')
            assert 'Approved and placed' in page.locator('#approvalStatus').inner_text()
            page.unroute('**/api/builder/review',absent)
            # Imported backups preserve content and embedded figures too.
            page.locator('#importDraft').set_input_files({'name':'draft.json','mimeType':'application/json','buffer':json.dumps(backup).encode()})
            page.wait_for_function('document.getElementById("builderMessage").textContent === "Editable draft opened."')
            page.locator('#checkPoster').click()
            page.locator('#consistencyResults').wait_for(state='visible')
            assert captured[-1][1]['poster_image'].startswith('data:image/png;base64,')
            assert all('imageData' not in section for section in captured[-1][1]['document']['sections'])
            page.get_by_role('button',name='Use as an unapproved draft').click()
            assert page.locator('#sectionText').input_value()=='Estimates remain uncertain.'
            assert 'Draft —' in page.locator('#approvalStatus').inner_text()
            assert 'changed after this review' in page.locator('#reviewStale').inner_text()
            page.locator('#approveSection').click()
            # PNG handoff and no repeated download while encoding.
            with page.expect_download() as download:
                page.locator('#downloadPoster').click()
            assert Path(download.value.path()).read_bytes().startswith(b'\x89PNG')
            page.screenshot(path='/tmp/posteriq-builder-desktop.png',full_page=True)
            page.set_viewport_size({'width':390,'height':844})
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            page.screenshot(path='/tmp/posteriq-builder-mobile.png',full_page=True)
            # Article imports are proposals first, and append without changing existing approvals or positions.
            page.set_viewport_size({'width':1440,'height':1100})
            with page.expect_download() as download:
                page.locator('#backupDraft').click()
            before_article=json.loads(Path(download.value.path()).read_text())
            page.locator('#articleImport summary').first.click()
            page.locator('#articleFile').set_input_files({'name':'paper.pdf','mimeType':'application/pdf','buffer':b'%PDF-fixture'})
            page.locator('#articleFocus').fill('The principal finding for clinicians')
            page.locator('#analyzeArticle').click()
            page.locator('#articleProposals').wait_for(state='visible')
            assert page.locator('#sectionSteps li').count()==3
            assert not page.locator('#articleUseMetadata').is_checked()
            assert page.locator('#articleFigureChoices input').is_checked()
            page.locator('#applyArticle').click()
            assert page.locator('#sectionSteps li').count()==5
            assert page.locator('#sectionText').input_value()=='Enrollment: 120 participants.'
            assert 'Draft —' in page.locator('#approvalStatus').inner_text()
            assert 'Page 2' in page.locator('#sectionSources').text_content()
            with page.expect_download() as download:
                page.locator('#backupDraft').click()
            after_article=json.loads(Path(download.value.path()).read_text())
            for old in before_article['sections']:
                new=next(s for s in after_article['sections'] if s['id']==old['id'])
                assert (new['text'],new['approved'],new['imageData'])==(old['text'],old['approved'],old['imageData'])
            for i,a in enumerate(after_article['sections']):
                for b in after_article['sections'][i+1:]:
                    x,y=a['rect'],b['rect']
                    assert min(x['x']+x['w'],y['x']+y['w'])<=max(x['x'],y['x']) or min(x['y']+x['h'],y['y']+y['h'])<=max(x['y'],y['y'])
            assert after_article['title']==before_article['title']
            imported_text=next(s for s in after_article['sections'] if s['title']=='Article findings')
            imported_figure=next(s for s in after_article['sections'] if s['title']=='Figure 1 · PDF page 2')
            assert imported_text['source_excerpts'][0]['page']==2
            assert imported_figure['caption']=='Figure 1. Observed response.'
            assert imported_figure['source_page']==2 and not imported_figure['approved']
            page.wait_for_function('document.getElementById("saveStatus").textContent.startsWith("Saved")')
            page.reload();page.get_by_text('Draft restored from this device',exact=True).wait_for()
            page.locator('#sectionSteps li > button:first-child').filter(has_text='Article findings').click()
            assert 'Page 2' in page.locator('#sectionSources').text_content()
            # The additional route can also start a fresh poster, without the guided-outline step.
            page.locator('#newPoster').click()
            page.locator('#articleImport summary').first.click()
            page.locator('#articleFile').set_input_files({'name':'paper.pdf','mimeType':'application/pdf','buffer':b'%PDF-fixture'})
            page.locator('#analyzeArticle').click();page.locator('#articleProposals').wait_for(state='visible')
            assert page.locator('#articleImportMode').input_value()=='new'
            page.locator('#applyArticle').click()
            assert page.locator('#sectionSteps li').count()==2
            assert page.locator('#sectionText').input_value()=='Enrollment: 120 participants.'
            assert 'Draft —' in page.locator('#approvalStatus').inner_text()
            # Visible removal works from the main editor and from the section list.
            page.locator('#removeSection').click()
            assert page.locator('#sectionSteps li').count()==1
            assert page.locator('#figureCaption').input_value()=='Figure 1. Observed response.'
            assert 'PDF page 2' in page.locator('#sectionSources').inner_text()
            page.get_by_role('button',name='Remove Figure 1 · PDF page 2',exact=True).click()
            assert page.locator('#sectionSteps li').count()==0
            assert page.locator('#setupForm').is_visible()
            assert not errors, errors
            browser.close()
        print('Builder browser checks passed: guided AI drafting, approvals, template stability, drag, figure upload, local restore, review image, explicit suggestion approval, PNG export, mobile layout, and source-linked article import (new and existing posters).')
    finally:
        server.shutdown();server.server_close()

if __name__=='__main__': main()
