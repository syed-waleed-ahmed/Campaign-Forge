import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Fragment, type ReactNode, useState } from "react";
import { Link, useNavigate } from "react-router";
import { NAMES, useConnectors } from "../api/connectors";
import { useSession } from "../api/queries";
import { useSources } from "../api/resultSources";
import {
  type ProviderUse,
  type Settings,
  signOutEverywhere,
  useOpenSessions,
  useSettings,
} from "../api/settings";
import { useWebhook } from "../api/webhook";
import { Members } from "../components/members/Members";
import { OwnPassword } from "../components/members/OwnPassword";
import { Outside } from "../components/sending/parts";
import { Confirm, Loading, Notice, PageTitle, Problem, State, Tag } from "../components/ui";
import { useMay } from "../lib/may";
import { took } from "../lib/runs";
import { count, moment, words } from "../lib/text";
import "./Settings.css";

const NUMBER = new Intl.NumberFormat("en");

/** How this installation is set, for reading, and who is signed in. */
export function SettingsPage() {
  const settings = useSettings();
  const session = useSession();
  const people = useMay("members") && session.data?.has_members === true;
  const member = session.data?.user === "member";
  return (
    <>
      <PageTitle>Settings</PageTitle>
      <div className="settings">
        <nav className="contents" aria-label="On this page">
          {Object.entries(PARTS)
            .filter(([id]) => settings.data || !(id in VALUES))
            .filter(([id]) => people || id !== "members")
            .filter(([id]) => member || id !== "password")
            .filter(([id]) => settings.data?.location || id !== "data")
            .map(([id, title]) => (
              <a key={id} href={`#${id}`}>
                {title}
              </a>
            ))}
        </nav>
        <div>
          {people && (
            <Part id="members">
              <Members />
            </Part>
          )}
          {settings.isPending && <Loading what="the settings" />}
          {settings.error && (
            <Problem
              title="The settings could not be loaded"
              error={settings.error}
              retry={() => void settings.refetch()}
            />
          )}
          {settings.data && <Values settings={settings.data} />}
          <Receiver />
          <Services />
          <ResultServices />
          {member && (
            <Part id="password">
              <OwnPassword />
            </Part>
          )}
          <Sessions />
          {settings.data && <p className="sub">Campaign Forge {settings.data.version}</p>}
        </div>
      </div>
    </>
  );
}

/** What comes from the settings of the server. */
const VALUES = {
  provider: "Model provider",
  models: "Models",
  keys: "Keys",
  limits: "Limits",
  data: "Your data",
};
/** What the page has, in its order. */
const PARTS = {
  members: "Members",
  ...VALUES,
  webhook: "Webhook",
  services: "Buffer and Brevo",
  results: "Results from services",
  password: "Your password",
  sessions: "Signed in",
};

function Part({ id, children }: { id: keyof typeof PARTS; children: ReactNode }) {
  return (
    <section className="panel" aria-labelledby={id}>
      <h2 id={id} tabIndex={-1}>
        {PARTS[id]}
      </h2>
      {children}
    </section>
  );
}

/** The environment variable that holds a value. */
function Name({ children }: { children: string }) {
  return <code className="sub">{children}</code>;
}

function Values({ settings }: { settings: Settings }) {
  const { call_limits: call, server_limits: server, location } = settings;
  const asked = settings.models.flatMap((use) => use.agents);
  const judges = [...new Set(asked.filter((name, index) => asked.indexOf(name) !== index))];
  return (
    <>
      <Notice title="These values are read only">
        They come from the file <code>.env</code>
        {location && (
          <>
            {" ("}
            <code>{location.env_file}</code>)
          </>
        )}{" "}
        and from the environment of the server. To change one, edit the file and start the server
        again. The name beside a value is the one to use there.
      </Notice>

      <Part id="provider">
        <dl className="values">
          <dt>
            Asked first <Name>CF_PROVIDER</Name>
          </dt>
          <dd>
            <Provider use={settings.provider} simulated={settings.simulated} />
          </dd>
          <dt>
            If it does not answer <Name>CF_FALLBACK_PROVIDERS</Name>
          </dt>
          <dd>
            {settings.fallbacks.length === 0 ? (
              "No other provider"
            ) : (
              <ol>
                {settings.fallbacks.map((use) => (
                  <li key={use.name}>
                    <Provider use={use} simulated={false} />
                  </li>
                ))}
              </ol>
            )}
          </dd>
          <dt>
            Only free providers <Name>CF_FREE_ONLY</Name>
          </dt>
          <dd>{settings.free_only ? "Yes" : "No"}</dd>
          <dt>Web research</dt>
          <dd>{settings.research_tools.map(words).join(", ") || "None"}</dd>
        </dl>
      </Part>

      <Part id="models">
        {settings.problems.length > 0 && (
          <Notice kind="warning" title="Some agents have no model, so a run that needs them fails">
            <ul>
              {settings.problems.map((problem) => (
                <li key={problem}>{problem}</li>
              ))}
            </ul>
          </Notice>
        )}
        {settings.models.length > 0 && (
          <table>
            <caption className="hidden">Models and the agents that use them</caption>
            <thead>
              <tr>
                <th scope="col">Model</th>
                <th scope="col">Asked by</th>
              </tr>
            </thead>
            <tbody>
              {settings.models.map((use) => (
                <tr key={`${use.provider}/${use.model}`}>
                  <th scope="row">
                    {use.provider}/{use.model}
                  </th>
                  <td>
                    <details>
                      <summary>{count(use.agents.length, "agent")}</summary>
                      {use.agents.join(", ")}
                    </details>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {judges.length > 0 && (
          <p className="hint">
            {judges.join(", ")}: in more than one row, because a text is judged by a different model
            than the one that wrote it.
          </p>
        )}
      </Part>

      <Part id="keys">
        <p className="hint">Only whether a key is set. No part of a key is ever shown.</p>
        <table>
          <caption className="hidden">Keys and whether they are set</caption>
          <thead>
            <tr>
              <th scope="col">Used for</th>
              <th scope="col">State</th>
            </tr>
          </thead>
          <tbody>
            {settings.keys.map((key) => (
              <tr key={key.setting}>
                <th scope="row">
                  {key.used_for} <Name>{key.setting}</Name>
                </th>
                <td>
                  <State mark={key.is_set ? "done" : "open"}>{key.is_set ? "Set" : "Not set"}</State>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Part>

      <Part id="limits">
        <dl className="values">
          <dt>
            Longest answer of a model <Name>CF_MAX_TOKENS</Name>
          </dt>
          <dd>{count(call.max_tokens, "token")}, if the agent has no limit of its own</dd>
          <dt>
            Repeated requests of one call <Name>CF_MAX_RETRIES</Name>
          </dt>
          <dd>At most {call.max_retries}</dd>
          <dt>
            Wait for an answer <Name>CF_REQUEST_TIMEOUT</Name>
          </dt>
          <dd>{took(call.request_timeout_s)}</dd>
          <dt>
            Requests to this server <Name>CF_API_RATE_LIMIT</Name>
          </dt>
          <dd>
            {NUMBER.format(server.requests_per_minute)} a minute with an API key,{" "}
            {NUMBER.format(server.browser_requests_per_minute)} in this app
          </dd>
          <dt>
            Starts of a run <Name>CF_API_RUN_LIMIT</Name>
          </dt>
          <dd>
            {NUMBER.format(server.run_starts_per_minute)} a minute for each user. A team counts as
            one.
          </dd>
          <dt>
            Runs at the same time <Name>CF_API_MAX_ACTIVE_RUNS</Name>
          </dt>
          <dd>{server.max_active_runs}</dd>
        </dl>
        <details>
          <summary>Limits of a run, for each type</summary>
          <table className="limits">
            <caption>
              A run pauses when it reaches one of these. Each resume starts to count again.
            </caption>
            <thead>
              <tr>
                <th scope="col">Type of campaign or run</th>
                <th scope="col">Model calls</th>
                <th scope="col">Tokens</th>
                <th scope="col">Time</th>
              </tr>
            </thead>
            <tbody>
              {settings.budgets.map((budget) => (
                <tr key={budget.workflow}>
                  <th scope="row">{budget.workflow}</th>
                  <td>{NUMBER.format(budget.max_llm_calls)}</td>
                  <td>{NUMBER.format(budget.max_total_tokens)}</td>
                  <td>{took(budget.max_wall_seconds)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      </Part>

      {location && (
        <Part id="data">
          <dl className="values">
            <dt>
              Campaigns, brands and notes <Name>CF_MEMORY_DB</Name>
            </dt>
            <dd>
              <code>{location.database}</code>
            </dd>
            <dt>
              Records of the runs <Name>CF_RUNS_DIR</Name>
            </dt>
            <dd>
              <code>{location.runs}</code>
            </dd>
          </dl>
        </Part>
      )}
    </>
  );
}

function Provider({ use, simulated }: { use: ProviderUse; simulated: boolean }) {
  return (
    <>
      {use.display_name}{" "}
      {use.refused ? (
        <Tag kind="warning">Refused, it is not free</Tag>
      ) : use.ready ? (
        !simulated && <span className="sub">key is set</span>
      ) : (
        <Tag kind="warning">Key is not set</Tag>
      )}{" "}
      {!use.has_model && <Tag kind="warning">No model is set</Tag>}
      <p className="sub">{use.data_use_notice}</p>
    </>
  );
}

/** Where approved texts go. The page behind the link says more, also what is wrong. */
function Receiver() {
  const { data } = useWebhook();
  return (
    <Part id="webhook">
      {data && (
        <p>
          {data.problem
            ? "Nothing is sent, because the settings of the webhook are not right."
            : data.host
              ? `Approved texts can go to ${data.host}.`
              : "Approved texts are sent nowhere."}{" "}
          <Name>CF_WEBHOOK_URL</Name>
        </p>
      )}
      <Link to="/deliveries">All deliveries</Link>
    </Part>
  );
}

/** What each of them takes, and where its key is made. */
const SERVICES = [
  {
    id: "buffer",
    takes: "Approved posts can go to your channels in Buffer, as drafts or for their day.",
    setting: "CF_BUFFER_API_KEY",
    keys: "https://publish.buffer.com/settings/api",
    hint: "The page has the button New Key. A key works for at most a year.",
  },
  {
    id: "brevo",
    takes: "Approved emails can go to Brevo as drafts. You send them there.",
    setting: "CF_BREVO_API_KEY",
    keys: "https://app.brevo.com/settings/keys/api",
    hint: "The page has the button Generate API key. A key ends after 90 days without use.",
  },
] as const;

/** Whether posts and emails can go to other services, and how to connect one that is missing. */
function Services() {
  const { data } = useConnectors();
  return (
    <Part id="services">
      {data && (
        <dl className="values">
          {SERVICES.map(({ id, takes, setting, keys, hint }) => {
            const { connected, problem } = data[id];
            return (
              <Fragment key={id}>
                <dt>
                  {NAMES[id]} <Name>{setting}</Name>
                </dt>
                <dd>
                  <State mark={connected ? "done" : problem ? "warning" : "open"}>
                    {connected ? "Key is set" : problem ? "Off" : "Not connected"}
                  </State>
                  <p className="sub">{problem ?? takes}</p>
                  {!connected && (
                    <p className="sub">
                      To connect it, <Outside to={keys}>make a key in {NAMES[id]}</Outside>, set it as{" "}
                      <code>{setting}</code> and start the server again. {hint}
                    </p>
                  )}
                </dd>
              </Fragment>
            );
          })}
        </dl>
      )}
    </Part>
  );
}

/** Which services can say on the Results page what a campaign did. */
function ResultServices() {
  const { data, error, refetch } = useSources();
  return (
    <Part id="results">
      {error && (
        <Problem
          title="The services could not be loaded"
          error={error}
          retry={() => void refetch()}
        />
      )}
      {data?.map((source) => (
        <div key={source.id}>
          <State mark={source.problem ? "warning" : "done"}>
            {source.name} {source.problem ? "cannot be asked" : "is set up"}
          </State>
          {source.problem && <p>{source.problem}</p>}
        </div>
      ))}
      {data && !data.some(({ counts }) => counts === "visits") && (
        <p>
          {data.length === 0 && "None. "}
          With Google Analytics, a campaign can take in the visits of its links without a file.{" "}
          <Name>CF_GA4_PROPERTY_ID</Name> <Name>CF_GA4_KEY_FILE</Name>
        </p>
      )}
      {data && (
        <p className="hint">
          The file <code>docs/RESULTS.md</code> has the steps.
        </p>
      )}
    </Part>
  );
}

/** Every browser that is signed in as this user. */
function Sessions() {
  const session = useSession();
  const sessions = useOpenSessions();
  const client = useQueryClient();
  const navigate = useNavigate();
  const [asking, setAsking] = useState(false);
  const signOut = useMutation({
    mutationFn: signOutEverywhere,
    onSuccess: async () => {
      await navigate("/login");
      client.clear();
    },
  });
  const user = session.data?.user;
  return (
    <Part id="sessions">
      {sessions.isPending && <Loading what="the open sessions" />}
      {sessions.error && (
        <Problem
          title="The open sessions could not be loaded"
          error={sessions.error}
          retry={() => void sessions.refetch()}
        />
      )}
      {sessions.data && sessions.data.length > 0 && (
        <>
          <table>
            <caption className="hidden">Open sessions, newest first</caption>
            <thead>
              <tr>
                <th scope="col">Since</th>
                <th scope="col">Ends</th>
              </tr>
            </thead>
            <tbody>
              {sessions.data.map((open) => (
                <tr key={open.started_at}>
                  <td>
                    {moment(open.started_at)} {open.current && <Tag>This browser</Tag>}
                  </td>
                  <td>{moment(open.expires_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {signOut.error && <Problem title="Nobody was signed out" error={signOut.error} />}
          <button type="button" disabled={signOut.isPending} onClick={() => setAsking(true)}>
            Sign out everywhere
          </button>
        </>
      )}
      {asking && (
        <Confirm
          title="Sign out everywhere?"
          confirm="Sign out everywhere"
          cancel="Stay signed in"
          onCancel={() => setAsking(false)}
          onConfirm={() => {
            setAsking(false);
            signOut.mutate();
          }}
        >
          {user === "local"
            ? "Every browser is signed out, this one too. To sign in again, start campaign-forge serve once more: it prints a new link."
            : user === "member"
              ? "Every browser where you are signed in is signed out, this one too. Your password stays."
              : "Every browser that uses your key is signed out, this one too. The key itself stays valid."}
        </Confirm>
      )}
    </Part>
  );
}
