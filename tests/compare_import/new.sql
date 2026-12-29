INSERT INTO accounts(id,kind,name,name_key,is_admin,is_private,created_at,updated_at) VALUES
  (1,'person','maple','maple',1,0,100000,100000), (2,'person','elm','elm',0,0,100000,100000),
  (3,'organisation','Trees','trees',0,1,100000,100000);
INSERT INTO emails(account_id,address,address_key,is_primary,verified_at,created_at) VALUES
  (1,'maple@example.invalid','maple@example.invalid',1,1,1),(2,'elm@example.invalid','elm@example.invalid',1,1,1);
INSERT INTO organisation_members VALUES (3,1,'owner',0,1);
INSERT INTO teams(organisation_id,name,name_key,code,issues,created_at) VALUES (3,'Plants','plants',1,1,1);
INSERT INTO team_members(organisation_id,team_id,account_id,created_at) VALUES (3,1,1,1);
INSERT INTO repositories(id,storage_key,owner_id,name,name_key,description,is_private,default_branch,created_at,updated_at,wiki_of)
  VALUES (1,'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa',1,'Sap','sap','From trees',1,'main',100000,100000,NULL),
         (2,'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb',1,'Sap.wiki','sap.wiki','',1,'main',100000,100000,1);
INSERT INTO repository_settings(repository_id,maintainers_may_edit,has_board) VALUES (1,0,0);
INSERT INTO collaborators VALUES (1,2,'write',1);
INSERT INTO repository_topics VALUES (1,'tree',1),(1,'maple',1);
INSERT INTO issue_numbers VALUES (1,3);
INSERT INTO milestones(repository_id,title,description,created_at,updated_at) VALUES (1,'Grow','Leaves',100000,100000);
INSERT INTO issues(id,repository_id,number,title,body,author_id,milestone_id,is_merge,created_at,updated_at) VALUES
  (1,1,1,'Seedling','Acorn',1,1,0,100000,100000),(2,1,2,'Water','Rain',1,NULL,0,100000,100000),
  (3,1,3,'Add shade','Cool',1,NULL,1,100000,100000);
INSERT INTO labels(repository_id,name,color,description,created_at) VALUES (1,'spring','abc123','Rainy',100000);
INSERT INTO issue_labels VALUES (1,1);
INSERT INTO issue_assignees VALUES (1,2,1);
INSERT INTO issue_dependencies VALUES (1,2,1,100000);
INSERT INTO reactions(issue_id,account_id,content,created_at) VALUES (1,1,'+1',100000);
INSERT INTO spent_times(issue_id,account_id,seconds,spent_at,created_at) VALUES (1,1,150,100000,100000);
INSERT INTO timeline(issue_id,kind,actor_id,body,created_at,updated_at) VALUES
  (1,'comment',2,'Rain!',100000,100000),(2,'closed',1,'',100000,100000),(2,'reopened',1,'',100000,100000);
INSERT INTO merge_requests(issue_id,base_branch,head_repository_id,head_branch,merge_base,head_commit)
  VALUES (3,'main',1,'shade','COMMIT','COMMIT');
INSERT INTO reviews(id,issue_id,author_id,state,body,commit_id,created_at,updated_at,submitted_at)
  VALUES (1,3,2,'approve','OK','COMMIT',100000,100000,100000);
INSERT INTO line_comments(review_id,issue_id,author_id,body,path,side,base_commit,head_commit,first_line,last_line,
                          hunk,placed_at,placed_base,created_at,updated_at)
  VALUES (1,3,2,'Good','shade','new','COMMIT','COMMIT',1,1,'diff --git a/shade b/shade
--- /dev/null
+++ b/shade
@@ -0,0 +1 @@
+Cool',1,'COMMIT',100000,100000);
INSERT INTO releases(repository_id,tag,target,title,body,is_draft,author_id,created_at,updated_at,published_at,tag_target)
  VALUES (1,'v1','main','Spring','Starts',0,1,100000,100000,100000,'COMMIT');
INSERT INTO protected_branches(repository_id,pattern,priority,approvals,created_at,updated_at)
  VALUES (1,'main',1,1,1,1),(1,'stable-*',3,1,1,1);
INSERT INTO protected_tags(repository_id,pattern,created_at,updated_at) VALUES (1,'v*',1,1);
INSERT INTO protected_tag_lists(protection_id,account_id) VALUES (1,2);
INSERT INTO protected_tag_lists(protection_id,account_id) VALUES (1,1);
INSERT INTO webhooks(repository_id,kind,url,events,is_active,created_at,updated_at)
  VALUES (1,'gitea','https://example.invalid/','["push"]',0,1,1);
INSERT INTO action_values(repository_id,kind,name,created_at,updated_at) VALUES (1,'secret','LEAF',1,1);
INSERT INTO action_values(repository_id,kind,name,value,created_at,updated_at) VALUES (1,'variable','SKY','blue',1,1);
INSERT INTO deploy_keys(repository_id,title,kind,content,fingerprint,can_write,is_active,created_at)
  VALUES (1,'garden','ssh-ed25519','c3ByaW5n','example',1,0,100000);
INSERT INTO avatars(account_id,version,picture,changed_at) VALUES (1,'aaaaaaaaaaaaaaaa',X'010203',1);
INSERT INTO avatars(repository_id,version,picture,changed_at) VALUES (1,'bbbbbbbbbbbbbbbb',X'040506',1);
UPDATE reviews SET historical=1;
INSERT INTO issue_references(target_id,from_repository_id,from_issue_id,closes,actor_id,created_at,historical)
  VALUES (2,1,3,1,1,100000,1);
INSERT INTO revisions(issue_id,title,body,edited_by,edited_at) VALUES (3,'Add shade','Shade',1,100000);
INSERT INTO commit_statuses(repository_id,commit_id,context,state,description,creator_id,created_at,historical)
  VALUES (1,'COMMIT','green','success','ok',2,100000,1);
