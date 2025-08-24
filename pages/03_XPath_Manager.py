import streamlit as st
import pandas as pd
from src.storage import ensure_db, list_xpaths, add_xpath, delete_xpath, load_yaml_defaults, list_clients, update_client_field
from src.scraper import test_xpath_on_url
from src.utils import SITES, FIELDS

st.set_page_config(page_title="XPath Manager", page_icon=None, layout="wide")
ensure_db()

st.title("XPath Manager")

site = st.selectbox("Site", SITES)
field = st.selectbox("Field", FIELDS)

st.subheader("Existing XPaths")
xlist = list_xpaths(site, field)
if xlist:
    df = pd.DataFrame(xlist).sort_values(by="priority").reset_index(drop=True)
    st.dataframe(df[["id","site","field","priority","xpath"]], use_container_width=True, hide_index=True)
    to_delete = st.multiselect("Delete IDs", df["id"].tolist())
    if st.button("Delete Selected"):
        for xid in to_delete:
            delete_xpath(xid)
        st.success("Deleted. Refresh to see updates.")
else:
    st.info("No custom XPaths yet. Defaults from YAML will be used.")

st.divider()
st.subheader("Add & Test XPath")

with st.form("add_xpath_form", clear_on_submit=False):
    xpath = st.text_input("XPath", placeholder="//h1//text() or //a[contains(.,'Website')]")
    priority = st.number_input("Priority (lower runs first)", min_value=1, value=1, step=1)
    sample_url = st.text_input("Sample URL for Test", placeholder="https://...")
    tested = st.form_submit_button("Test XPath")

    if tested and sample_url.strip() and xpath.strip():
        with st.spinner("Testing..."):
            res = test_xpath_on_url(sample_url.strip(), xpath.strip(), field, want_all=True)
        st.write("Fetch/Parse status:", res.get("status"))
        if not res.get("ok"):
            st.error(res.get("error"))
        else:
            if field == "website":
                results = res.get("results", [])
                if results:
                    df = pd.DataFrame(results)
                    st.dataframe(df, use_container_width=True, height=240)
                    idx = st.number_input("Pick a result row to use", min_value=0, max_value=len(results)-1, value=0, step=1)
                    picked = results[int(idx)]
                    st.write("Selected:", picked)
                    # Apply to SSOT
                    st.markdown("---")
                    st.subheader("Apply to SSOT")
                    clients = list_clients()
                    if clients:
                        c_map = {f"{c['name']} (ID {c['id']})": c['id'] for c in clients}
                        c_choice = st.selectbox("Client", list(c_map.keys()), key="apply_client_web")
                        cid = c_map[c_choice]
                        if st.button("Use selected link as SSOT Website"):
                            update_client_field(cid, "ssot_website", picked.get("href",""))
                            st.success("SSOT Website updated.")
                    else:
                        st.info("No clients available.")
                else:
                    st.warning("No results from that XPath.")
            else:
                vals = res.get("results", [])
                if vals:
                    df = pd.DataFrame({"value": vals})
                    st.dataframe(df, use_container_width=True, height=240)
                    idx = st.number_input("Pick a result row to use", min_value=0, max_value=len(vals)-1, value=0, step=1)
                    picked = vals[int(idx)]
                    st.write("Selected:", picked)
                    st.markdown("---")
                    st.subheader("Apply to SSOT")
                    clients = list_clients()
                    if clients:
                        c_map = {f"{c['name']} (ID {c['id']})": c['id'] for c in clients}
                        c_choice = st.selectbox("Client", list(c_map.keys()), key="apply_client_text")
                        cid = c_map[c_choice]
                        field_map = {"name":"ssot_name","address":"ssot_address","phone":"ssot_phone","hours":"ssot_hours"}
                        if st.button(f"Use selected value for SSOT {field.title()}"):
                            update_client_field(cid, field_map[field], picked)
                            st.success(f"SSOT {field.title()} updated.")
                    else:
                        st.info("No clients available.")
                else:
                    st.warning("No results from that XPath.")

    # Save (does not depend on test)
    save_clicked = st.form_submit_button("Save XPath")
    if save_clicked and xpath.strip():
        add_xpath(site, field, priority, xpath.strip())
        st.success("XPath saved. Refresh above to see it listed.")

st.divider()
st.subheader("YAML Defaults (read-only)")
defaults = load_yaml_defaults()
st.code(str(defaults.get(site, {}))[:2000])
