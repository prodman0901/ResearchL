import notify
links = [
 ("LinkedIn (toggle 'Set alert' on)", "https://www.linkedin.com/jobs/search/?keywords=Product%20Manager&location=India&f_TPR=r86400&sortBy=DD"),
 ("LinkedIn, Senior PM", "https://www.linkedin.com/jobs/search/?keywords=Senior%20Product%20Manager&location=India&f_TPR=r86400&sortBy=DD"),
 ("Naukri ('Create job alert')", "https://www.naukri.com/product-manager-jobs-in-india"),
 ("Indeed ('Get new jobs for this search by email')", "https://in.indeed.com/jobs?q=product+manager&l=India&sort=date"),
 ("foundit", "https://www.foundit.in/srp/results?query=product%20manager&locations=India&sort=1"),
 ("Glassdoor (Create alert)", "https://www.glassdoor.co.in/Job/india-product-manager-jobs-SRCH_IL.0,5_IN115_KO6,21.htm"),
 ("Instahyre", "https://www.instahyre.com/search-jobs/?skills=product%20manager"),
 ("Cutshort", "https://cutshort.io/jobs/product-manager-jobs"),
 ("Wellfound", "https://wellfound.com/role/product-manager"),
 ("iimjobs", "https://www.iimjobs.com/k/product-manager-jobs"),
 ("Google Jobs ('Get email alerts')", "https://www.google.com/search?q=product+manager+jobs+in+bengaluru&ibp=htl;jobs"),
]
msg = ("Job alerts, 1 minute each. Open the link, tap the alert / email-me button, frequency daily, to your job Gmail. "
       "The system then reads those emails and adds every product role automatically.\n\n" + "\n".join(f"{i+1}. {n}\n   {u}" for i, (n, u) in enumerate(links)))
print("sent:", notify.send(msg))
