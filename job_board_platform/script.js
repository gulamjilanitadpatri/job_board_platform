const $ = s => document.querySelector(s);
let me = null;
let authMode = "login";
let jobsCache = [];

async function api(url, options = {}) {
  const response = await fetch(url, { credentials: "same-origin", ...options });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || "Request failed.");
  return data;
}
function toast(message) {
  const el = $("#toast"); el.textContent = message; el.classList.add("show");
  setTimeout(() => el.classList.remove("show"), 3000);
}
function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
}
function salary(job) {
  if (job.salary_min == null && job.salary_max == null) return "Salary not specified";
  return `₹${job.salary_min ?? "—"} – ₹${job.salary_max ?? "—"}`;
}
async function loadJobs() {
  const form = new FormData($("#searchForm"));
  const params = new URLSearchParams();
  for (const [k,v] of form.entries()) if (v) params.set(k,v);
  jobsCache = await api("/api/jobs?" + params.toString());
  $("#jobCount").textContent = `${jobsCache.length} open role${jobsCache.length === 1 ? "" : "s"}`;
  $("#jobsList").innerHTML = jobsCache.length ? jobsCache.map(j => `
    <article class="job-card">
      <span class="pill">${esc(j.job_type)}</span><h3>${esc(j.title)}</h3>
      <div class="company">${esc(j.company_name)}</div>
      <div class="job-meta"><span class="pill">${esc(j.location)}</span><span class="pill">${esc(j.skills || "Skills not specified")}</span></div>
      <p>${esc(j.description.slice(0,145))}${j.description.length>145?"…":""}</p>
      <div class="job-bottom"><strong>${salary(j)}</strong><button data-apply="${j.id}">Apply now</button></div>
    </article>`).join("") : '<div class="empty-state">No matching jobs found. Try changing your search filters.</div>';
  $("#jobsList").querySelectorAll("[data-apply]").forEach(b => b.addEventListener("click", () => applyToJob(Number(b.dataset.apply))));
}
$("#searchForm").addEventListener("submit", e => { e.preventDefault(); loadJobs().catch(err => toast(err.message)); });

async function applyToJob(jobId) {
  if (!me) { toast("Sign in as a candidate to apply."); openAuth("login"); return; }
  if (me.role !== "candidate") return toast("Only candidate accounts can apply.");
  try {
    const resumes = await api("/api/resumes");
    let resumeId = null;
    if (resumes.length) {
      const choice = prompt("Enter resume ID to attach, or leave blank to apply without a resume:\n" +
        resumes.map(r => `${r.id}: ${r.original_filename}`).join("\n"));
      if (choice === null) return;
      if (choice.trim()) resumeId = Number(choice);
    } else if (!confirm("You have not uploaded a resume. Apply without one?")) return;
    await api("/api/applications", {
      method:"POST", headers:{"Content-Type":"application/json"},
      body:JSON.stringify({job_id:jobId,resume_id:resumeId})
    });
    toast("Application submitted."); await loadMyApplications(); await loadNotifications();
  } catch(err) { toast(err.message); }
}

function openAuth(mode) {
  authMode = mode;
  const register = mode === "register";
  $("#dialogTitle").textContent = register ? "Create your account" : "Sign in";
  $("#authSubmit").textContent = register ? "Create account" : "Sign in";
  ["nameField","roleField"].forEach(id => $("#" + id).classList.toggle("hidden", !register));
  updateCompanyFields();
  $("#switchAuth").innerHTML = register
    ? 'Already registered? <button class="text-button" id="switchAuthButton" type="button">Sign in</button>'
    : 'New here? <button class="text-button" id="switchAuthButton" type="button">Create account</button>';
  $("#switchAuthButton").addEventListener("click", () => openAuth(register ? "login" : "register"));
  $("#authDialog").showModal();
}
function updateCompanyFields() {
  const show = authMode === "register" && $("#roleSelect").value === "employer";
  ["companyField","companyDescriptionField","websiteField"].forEach(id => $("#" + id).classList.toggle("hidden", !show));
}
$("#roleSelect").addEventListener("change", updateCompanyFields);
$("#authButton").addEventListener("click", () => openAuth("login"));
$("#loginButton").addEventListener("click", () => openAuth("login"));
$("#registerButton").addEventListener("click", () => openAuth("register"));
$("#authForm").addEventListener("submit", async e => {
  e.preventDefault();
  const data = Object.fromEntries(new FormData(e.currentTarget).entries());
  try {
    const result = await api(authMode === "register" ? "/api/register" : "/api/login", {
      method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(data)
    });
    me = result.user; $("#authDialog").close(); e.currentTarget.reset();
    toast(result.message); await refreshWorkspace();
  } catch(err) { toast(err.message); }
});
$("#logoutButton").addEventListener("click", async () => {
  try { await api("/api/logout",{method:"POST"}); me=null; await refreshWorkspace(); toast("Signed out."); }
  catch(err){toast(err.message);}
});

async function refreshWorkspace() {
  $("#currentUser").textContent = me ? `${me.name} · ${me.role}` : "Sign in to access your workspace";
  $("#authButton").classList.toggle("hidden", !!me);
  $("#logoutButton").classList.toggle("hidden", !me);
  document.querySelectorAll(".candidate-only").forEach(x=>x.classList.toggle("hidden",!me||me.role!=="candidate"));
  document.querySelectorAll(".employer-only").forEach(x=>x.classList.toggle("hidden",!me||me.role!=="employer"));
  document.querySelectorAll(".admin-only").forEach(x=>x.classList.toggle("hidden",!me||me.role!=="admin"));
  if (!me) {
    $("#notifications").innerHTML='<p class="muted">Sign in to see notifications.</p>';
    return;
  }
  await loadNotifications();
  if(me.role==="candidate"){await loadResumes();await loadMyApplications();}
  if(me.role==="employer"){await loadEmployerJobs();await loadReceivedApplications();}
  if(me.role==="admin") await loadAdmin();
}
async function loadResumes() {
  const rows=await api("/api/resumes");
  $("#resumeList").innerHTML=rows.map(r=>`<div class="mini-row">${esc(r.original_filename)}<small>ID ${r.id} · ${esc(r.uploaded_at)}</small></div>`).join("") || '<p class="muted">No resumes uploaded yet.</p>';
}
$("#resumeForm").addEventListener("submit",async e=>{
  e.preventDefault(); const fd=new FormData(e.currentTarget);
  try{await api("/api/resumes",{method:"POST",body:fd});e.currentTarget.reset();toast("Resume uploaded.");await loadResumes();}
  catch(err){toast(err.message);}
});
async function loadMyApplications(){
 const rows=await api("/api/my/applications");
 $("#myApplications").innerHTML=rows.map(a=>`<div class="mini-row"><div><strong>${esc(a.title)}</strong><small>${esc(a.company_name)} · ${esc(a.location)} · ${esc(a.applied_at)}</small></div><span class="pill">${esc(a.status)}</span></div>`).join("")||'<p class="muted">No applications submitted yet.</p>';
}
$("#jobForm").addEventListener("submit",async e=>{
 e.preventDefault();const data=Object.fromEntries(new FormData(e.currentTarget).entries());
 try{await api("/api/jobs",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data)});
 e.currentTarget.reset();toast("Job published.");await loadEmployerJobs();await loadJobs();}
 catch(err){toast(err.message);}
});
async function loadEmployerJobs(){
 const rows=await api("/api/my/jobs");
 $("#employerJobs").innerHTML=rows.map(j=>`<div class="mini-row"><div><strong>${esc(j.title)}</strong><small>${esc(j.location)} · ${esc(j.created_at)}</small></div><select data-job-status="${j.id}"><option ${j.status==="Open"?"selected":""}>Open</option><option ${j.status==="Closed"?"selected":""}>Closed</option></select></div>`).join("")||'<p class="muted">You have not posted any jobs.</p>';
 $("#employerJobs").querySelectorAll("[data-job-status]").forEach(s=>s.addEventListener("change",async()=>{
  try{await api(`/api/jobs/${s.dataset.jobStatus}`,{method:"PATCH",headers:{"Content-Type":"application/json"},body:JSON.stringify({status:s.value})});toast("Job status updated.");await loadJobs();}
  catch(err){toast(err.message);}
 }));
}
async function loadReceivedApplications(){
 const rows=await api("/api/employer/applications");
 $("#receivedApplications").innerHTML=rows.map(a=>`<div class="mini-row"><div><strong>${esc(a.candidate_name)} · ${esc(a.job_title)}</strong><small>${esc(a.candidate_email)} · ${esc(a.applied_at)} ${a.original_filename?`· Resume: ${esc(a.original_filename)} <a href="/api/resumes/${a.resume_id}/download">Download</a>`:""}</small></div><select data-app-status="${a.id}">${["Submitted","Reviewed","Shortlisted","Rejected","Hired"].map(s=>`<option ${a.status===s?"selected":""}>${s}</option>`).join("")}</select></div>`).join("")||'<p class="muted">No applications received yet.</p>';
 $("#receivedApplications").querySelectorAll("[data-app-status]").forEach(s=>s.addEventListener("change",async()=>{
  try{await api(`/api/applications/${s.dataset.appStatus}`,{method:"PATCH",headers:{"Content-Type":"application/json"},body:JSON.stringify({status:s.value})});toast("Application status updated.");await loadNotifications();}
  catch(err){toast(err.message);}
 }));
}
async function loadNotifications(){
 const rows=await api("/api/notifications");
 $("#notifications").innerHTML=rows.map(n=>`<div class="mini-row"><div>${esc(n.message)}<small>${esc(n.created_at)}</small></div>${n.is_read?"":"<span class='pill'>New</span>"}</div>`).join("")||'<p class="muted">No notifications yet.</p>';
}
$("#readNotifications").addEventListener("click",async()=>{if(!me)return;try{await api("/api/notifications/read",{method:"POST"});await loadNotifications();}catch(err){toast(err.message);}});
async function loadAdmin(){
 const [s,users]=await Promise.all([api("/api/admin/stats"),api("/api/admin/users")]);
 $("#adminStats").innerHTML=[["Users",s.users],["Candidates",s.candidates],["Employers",s.employers],["Jobs",s.jobs],["Open jobs",s.open_jobs],["Applications",s.applications]].map(([k,v])=>`<div class="stat"><span>${k}</span><strong>${v}</strong></div>`).join("");
 $("#adminUsers").innerHTML="<h3>Registered users</h3>"+users.map(u=>`<div class="mini-row"><div><strong>${esc(u.name)}</strong><small>${esc(u.email)}</small></div><span class='pill'>${esc(u.role)}</span></div>`).join("");
}
(async()=>{
 try{const data=await api("/api/me");me=data.user;await loadJobs();await refreshWorkspace();}
 catch(err){toast(err.message);}
})();
