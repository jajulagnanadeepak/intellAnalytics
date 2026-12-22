# Zippto Intelligence user guide

For people who use the dashboard: finance, growth, operations and data teams.

## Getting in

- **Home page** (`/`): what the platform does. Use **Sign in** or **Get started**.
- **Create an account** (`/register`): your name, work email, a password of at least 12 characters, and
  acceptance of the terms. New accounts can open the **Executive Overview**. Ask an administrator for a role
  that includes more.
- **Sign in** (`/login`): tick **Remember me** to stay signed in for up to 8 hours, even after closing the
  browser. Leave it unticked on a shared computer.
- **Forgot your password?** Your administrator sets a temporary one. Change it afterwards under
  **Settings → Change password**.
- After 8 hours, or when your password changes, the session ends. The sign-in page then says so and brings
  you back to the page you were on.
- **Sign out** from the avatar menu at the top right, or from the button next to your name in the sidebar.

## Finding your way

The sidebar groups pages into **Performance**, **Decisions**, **Data** and **Account**. You only see the
pages your role includes. **Collapse** narrows the sidebar to icons; hover over an icon to see the page name.
On a phone or a narrow tablet, open the navigation with the menu button at the top left.

The top bar shows where you are, how recent the data is (**Data to …**, select it for details), the theme
switch, and your account menu.

### Filters

Performance pages share one filter bar: period (since launch, all data or custom dates), week, city, store,
night or day, hour, experiment group and cohort. Filters stay as you move between pages and survive a
reload. **Reset** clears them. **Views** saves the current combination under a name. **Export** downloads
the selected orders as CSV. On a phone, the filters open in a panel; press **Show results** to apply them.

## The pages

| Page | What it answers | Things to try |
|---|---|---|
| Executive Overview | How is the business doing in the selected period? | Select a KPI card to see its formula, source table and the latest orders behind it. The ⓘ on a card gives the definition. |
| Orders Analytics | When and where were orders placed? | Show a chart as a table and select a week, hour or order to drill down. |
| Night vs Day | How do night orders (00:00–04:00 IST) compare with day orders? | Read margin per order and on-time delivery side by side. |
| Unit Economics | Where does the money from one order go? | Follow the waterfall from GMV to contribution margin; try the break-even calculator. |
| City Performance | Which cities and stores make or lose money? | Select a city to see its stores. |
| Experimentation Studio | Did free delivery work? | Check the validity checks first, then read effects and their confidence intervals. "Inconclusive" means the data cannot tell. |
| Customer Intelligence | Do night customers come back? | Switch the retention scope; compare new and returning customers. |
| Demand Forecasting | How many night orders should we expect in the next four weeks? | Pick a city or a model; the shaded band is the 95% interval. |
| Scenario Simulator | What happens if costs or fees change? | Move the sliders, compare up to six scenarios, save the ones you want to keep. |
| AI Data Assistant | Ask a question in plain words. | Start with a suggested question. Answers show their SQL, data and sources. **New conversation** starts over. Without a connected language model, unknown questions are declined, not guessed. |
| Reports and CFO Memo | A summary to share | Download PDF or CSV; schedule a weekly report. |
| Data Quality Center | Can the numbers be trusted? | See rejected rows, rule checks and the quality score per file. |
| SQL Explorer | Your own read-only queries | Queries are limited in time and rows; columns outside your role are hidden. |
| Pipeline Monitoring | When was the data last refreshed, and did it work? | Open a run to see its steps and log. |
| Settings | Your profile, theme and password; accounts (administrators) | Administrators create accounts, change roles and remove access here. |

## Reading the numbers

- **Night** means orders placed from 00:00 to 04:00 IST.
- **Contribution margin** is net revenue minus rider, packaging and store costs. Store cost is counted for
  every store-night in the selection, including nights without orders.
- KPI changes compare with the equally long period just before the selection. "No comparison period" means
  the data does not reach back far enough.
- Red numbers are losses or changes in the wrong direction; green ones are changes in the right direction.
- A chart with nothing to show says "No orders match these filters". Change the filters or press **Reset**.
- If a panel shows an error, select **Try again**. The first calculation after new data can take up to half
  a minute.

## Theme and accessibility

Switch between dark and light themes in the top bar or in Settings; the choice is remembered on this device.
Every page works with the keyboard alone: **Tab** moves between controls, and **Skip to content** is the first
stop. Every chart can be shown as a table.
