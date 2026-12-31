import logging
import threading
import time

from app.agents.context import AgentFailed, Context, Stopped
from app.agents.model import ModelUnavailable
from app.agents.registry import AGENTS
from app.models.agent_model import AgentModel
from app.models.chat_model import ChatModel
from app.services.scrape_worker import scrape_worker

log = logging.getLogger(__name__)

IDLE_SECONDS = 3
PLAN_SECONDS = 60
MODEL_WAIT_SECONDS = 30


class Orchestrator:
    """
    Runs one agent task at a time: a graphics card serves one model well, not several.
    Agents never call each other. They meet only through proposals a person approved.
    """

    def __init__(self):
        self._started = False
        self._work_waiting = threading.Event()
        self.problem = None  # shown in the admin panel

    def start(self):
        if not self._started:
            self._started = True
            threading.Thread(target=self._work, name='agents', daemon=True).start()

    def wake(self):
        """Somebody asked in a chat: do not wait for the next look at the queue"""
        self._work_waiting.set()

    def _work(self):
        scrape_worker.migrated.wait()
        planned = 0
        while True:
            try:
                if time.monotonic() - planned > PLAN_SECONDS or not planned:
                    AgentModel.plan()
                    planned = time.monotonic()
                self._work_waiting.clear()
                if not self.step():
                    self._work_waiting.wait(MODEL_WAIT_SECONDS if self.problem else IDLE_SECONDS)
            except Exception as e:
                log.error('Agent error, continuing: %r', e)
                time.sleep(IDLE_SECONDS)

    def step(self):
        """Do one task. Returns False if there was nothing to do or no model."""
        run = AgentModel.claim()
        if not run:
            return False
        agent, context = AGENTS[run['agent']], None
        try:
            history = ChatModel.history(run) if run['chat_id'] else ()
            # Whose data may be read comes from the saved login, never from the question
            context = Context(agent, run['model'], lambda steps: AgentModel.still_wanted(run, steps, context.used), run['requested_by'], history)
            output = agent.module.run(context, run['input'])
            output['warnings'] = context.warnings
            AgentModel.finish(run, context, output)
        except Stopped:
            if run['chat_id']:  # changes nothing if the user stopped it
                AgentModel.finish(run, context, error='The agents were switched off')
            else:
                AgentModel.put_back(run)
        except ModelUnavailable as e:
            self.problem = str(e)
            if run['chat_id']:  # tell the person now, instead of letting them wait
                AgentModel.finish(run, context, error=str(e))
                return True
            AgentModel.put_back(run)
            return False
        except AgentFailed as e:
            AgentModel.finish(run, context, error=str(e))
        except Exception:
            log.exception('Agent %s failed on task %s', run['agent'], run['id'])
            AgentModel.finish(run, context, error='Something went wrong. See the server log')
        self.problem = None
        return True


orchestrator = Orchestrator()
