/* Run against a fresh server database. Pass Playwright's module path in CIJIAN_PLAYWRIGHT. */
const assert = require("node:assert/strict");
const {createServer} = require("node:http");
const { chromium } = require(process.env.CIJIAN_PLAYWRIGHT || "playwright");
const base = process.env.CIJIAN_URL || "http://127.0.0.1:18765";

async function run() {
  const browser = await chromium.launch({
    ...(process.env.CIJIAN_BROWSER ? { executablePath: process.env.CIJIAN_BROWSER } : {}),
  });
  const errors = [];
  let mock;
  try {
    const page = await browser.newPage({ viewport: { width: 724, height: 828 } });
    page.on("pageerror", error => errors.push(error.message));
    const button = name => page.getByRole("button", { name, exact: true });
    const text = value => page.getByText(value, { exact: true }).first();
    const get = async (path, body) => {
      const url = base + "/api/" + path;
      const response = body ? await page.request.post(url, { data: body }) : await page.request.get(url);
      assert(response.ok(), await response.text());
      return response.json();
    };
    const learn = async () => (await get("session", { mode: "learn" })).question;
    const lookup=page.locator("#quick-lookup");
    const doubleClickWord = async (target, word) => {
      const rect=await target.evaluate((el,needle)=>{
        const walker=document.createTreeWalker(el,NodeFilter.SHOW_TEXT);
        while(walker.nextNode()){
          const node=walker.currentNode,start=node.data.indexOf(needle);
          if(start<0)continue;
          const range=document.createRange();
          range.setStart(node,start);range.setEnd(node,start+needle.length);
          const box=range.getBoundingClientRect();
          return {x:box.x+box.width/2,y:box.y+box.height/2};
        }
        throw Error("word not found");
      },word);
      await page.mouse.dblclick(rect.x,rect.y);
      await lookup.waitFor();
      await lookup.locator(".lookup-source").waitFor();
    };
    const editPracticeNote = async () => {
      const option = page.locator(".choice").first();
      const onQuestion = await option.count() > 0;
      if (onQuestion) await option.click();
      await button("笔记").click();
      await button("添加笔记").click();
      await page.locator("#note-body").fill("从题目添加笔记");
      await button("保存笔记").click();
      await page.locator(".study-notes").getByText("从题目添加笔记",{exact:true}).waitFor();
      await page.locator(".study-notes .lineitem").filter({hasText:"从题目添加笔记"}).getByRole("button",{name:"编辑"}).click();
      await page.locator("#note-body").fill("从题目修改笔记");
      await button("保存笔记").click();
      await page.locator(".study-notes").getByText("从题目修改笔记",{exact:true}).waitFor();
      await page.locator(".study-notes .lineitem").filter({hasText:"从题目修改笔记"}).getByRole("button",{name:"删除"}).click();
      await button("删除笔记").click();
      await button("添加笔记").waitFor();
      assert.equal(await page.locator(".study-notes").getByText("从题目修改笔记").count(),0);
      await button("关闭").click();
      if (onQuestion) assert.equal(await option.getAttribute("aria-pressed"), "true");
    };
    const answer = async (kind, isCorrect, mode="learn") => {
      const {question:q} = await get("session", {mode});
      assert.equal(q.type, kind);
      const word = await get("words/" + q.word_id);
      const firstSense = word.senses[0];
      if(kind==="recall"){
        await button(isCorrect?"认识":"不认识").click();
      }else if(kind==="spelling"){
        await page.locator("#spelling-answer").fill(isCorrect?word.word:"misspelled");
        await button("确认答案").click();
      }else{
        const label = { meaning: [firstSense.pos,firstSense.gloss].filter(Boolean).join(" "),
          reverse: word.word, distinguish: word.word, cloze: word.cloze.answer }[kind];
        const option = q.options.find(o => (o.label === label) === isCorrect);
        assert(option, label);
        await page.locator('.choice[data-id="' + option.id + '"]').click();
        await button("确认答案").click();
      }
      if (isCorrect||kind==="recall") {
        await page.locator(".practice-card .headword").waitFor();
        assert.equal(await page.locator(".practice-card .headword").textContent(), word.word);
        assert.equal(await page.locator(".practice-card .example-en:visible").count(),
          word.exam_examples?.length||word.examples.length);
        assert.equal(await page.locator("main").getByText("答对了", {exact:true}).count(), 0);
      } else {
        await page.locator("section.feedback.wrong .practice-examples").waitFor();
        assert.equal(await page.locator("section.feedback.wrong .example-zh:visible").count(), word.exam_examples?.length ? 1 : 0);
      }
      return q;
    };

    await page.goto(base);
    await page.getByRole("heading", { name: /今日[已未]打卡/ }).waitFor();
    if(process.env.CIJIAN_CARD_AI){
      await page.setViewportSize({width:1144,height:914});
      const card=async (id,word)=>{
        await page.goto(base+"/#/word/"+id);
        await page.getByRole("heading",{name:word,exact:true}).waitFor();
      };
      await card("w0368","issue");
      const firstExample=page.locator(".word-main .example").first();
      assert.equal(await firstExample.locator(".example-en").evaluate(el=>getComputedStyle(el).fontSize),
        await firstExample.locator(".example-sense").evaluate(el=>getComputedStyle(el).fontSize));
      assert.equal(await page.locator(".senses strong").getByText("问题",{exact:true}).count(),1);
      assert.equal(await page.locator(".senses strong em").getByText("发布",{exact:true}).count(),1);
      assert.equal(await text("熟词僻义").count(),0);
      assert(await button("上一页").isDisabled());
      await button("下一页").click();
      assert.equal(await page.getByRole("tab",{name:"例句",exact:true}).getAttribute("aria-selected"),"true");
      await page.getByRole("tab",{name:"例句",exact:true}).press("ArrowLeft");
      assert.equal(await page.getByRole("tab",{name:"真题",exact:true}).getAttribute("aria-selected"),"true");
      await button("下一页").click();
      await button("上一页").click();
      await firstExample.waitFor();
      await button("加入单词本").click();
      const title=page.locator("#modal .notebook-dialog-title");
      await title.waitFor();
      assert.equal(await title.evaluate(el=>el.getBoundingClientRect().height),45);
      await button("关闭").click();
      const notebook=await get("notebooks",{name:"分页收藏回归 "+Date.now(),word_id:"w0368"});
      await button("加入单词本").click();
      const membership=page.locator(`[data-book-id="${notebook.id}"]`);
      await membership.getByText("取消收藏",{exact:true}).click();
      await membership.getByText("收藏 · 0 词",{exact:true}).waitFor();
      assert.equal((await get("notebooks/"+notebook.id)).items.length,0);
      await membership.getByText("收藏 · 0 词",{exact:true}).click();
      await membership.getByText("取消收藏",{exact:true}).waitFor();
      assert.equal((await get("notebooks/"+notebook.id)).items.length,1);
      await button("关闭").click();
      await card("w0440","lack");
      await text("lack localized alert-issuing criteria.").waitFor();
      assert(await page.getByRole("link",{name:/2025 英语二 · Text 3 · 第 32 题 B 选项/}).isVisible());
      await card("w0002","be");
      await page.getByRole("tab",{name:"真题",exact:true}).click();
      await page.getByRole("heading",{name:"真题出处",exact:true}).waitFor();
      assert.equal(await page.getByRole("heading",{name:"考研真题例句",exact:true}).count(),0);
      await card("w0523","financial");
      await text("The financial problem with the USPS is caused partly by its rigid management.").waitFor();
      assert.equal(await page.locator(".word-main .example").filter({hasText:/_{2,}/}).count(),0);

      const calls=[];
      mock=createServer(async (request,response)=>{
        const chunks=[];
        for await(const chunk of request)chunks.push(chunk);
        const {messages}=JSON.parse(Buffer.concat(chunks).toString());
        calls.push(messages);
        response.writeHead(200,{"Content-Type":"application/json"});
        response.end(JSON.stringify({choices:[{message:{content:"# 词义辨析\n- **重点**和*斜体*\n- <img src=x onerror=alert(1)>\n\n1. 示例"}}]}));
      });
      await new Promise(resolve=>mock.listen(0,"127.0.0.1",resolve));
      await get("model",{enabled:true,base_url:"http://127.0.0.1:"+mock.address().port+"/v1",model:"test-model",api_key:""});
      const input=page.locator("#chat-question"),context=page.locator("#chat-context");
      const ask=async question=>{
        await input.fill(question);
        await button("发送问题").click();
        await page.waitForFunction(()=>!document.querySelector("#chat-send").disabled);
        return calls.at(-1);
      };
      await card("w0481","concern");
      await button("AI 助教").click();
      assert.equal(await context.textContent(),"concern");
      await ask("concern 的意思");
      await page.locator(".chat-rich h3").getByText("词义辨析").waitFor();
      assert.equal(await page.locator(".chat-rich ul strong").textContent(),"重点");
      assert.equal(await page.locator(".chat-rich ul em").textContent(),"斜体");
      assert.equal(await page.locator(".chat-rich ol li").textContent(),"示例");
      assert.equal(await page.locator(".chat-rich img").count(),0);
      await page.locator(".chat-rich").getByText("<img src=x onerror=alert(1)>",{exact:true}).waitFor();
      await input.fill("这是 concern 草稿");
      await button("关闭 AI 问答").click();
      await card("w0267","effect");
      await button("AI 助教").click();
      assert.equal(await context.textContent(),"effect");
      assert.equal(await page.locator(".chat-turn").count(),0);
      assert.equal(await input.inputValue(),"");
      await ask("effect 的意思");
      await button("选择会话词条").click();
      await page.getByLabel("搜索会话词条").fill("concern");
      await page.locator("#chat-word-hits").getByText("concern",{exact:true}).click();
      assert.equal(await input.inputValue(),"这是 concern 草稿");
      await button("选择会话词条").click();
      await button("当前词").click();
      assert.equal(await context.textContent(),"effect");
      assert.equal(await page.locator(".chat-user").textContent(),"effect 的意思");
      await page.getByLabel("回答方式").selectOption("general");
      assert.equal(await page.locator(".chat-turn").count(),0);
      assert.equal((await ask("怎样学习？")).length,2);
      await button("关闭 AI 问答").click();
      await card("w0481","concern");
      await button("AI 助教").click();
      assert.equal(await page.locator(".chat-user").textContent(),"concern 的意思");
      const pair=await ask("这个词和 effect 有什么区别？");
      assert.equal(await context.textContent(),"concern / effect");
      assert(pair[0].content.includes("“这个词”指代"));
      assert(pair[0].content.includes('"word": "effect"'));
      assert.equal(pair.length,2);
      const switched=await ask("effect 和 concern 的区别");
      assert(switched.some(message=>message.content==="这个词和 effect 有什么区别？"));
      await button("提炼为记忆").last().click();
      await page.getByRole("heading",{name:"保存问答摘要"}).waitFor();
      assert.deepEqual(await page.locator("#target-selected b").allTextContents(),["concern","effect"]);
      await page.locator("#note-body").fill("对比学习笔记");
      await button("保存笔记").click();
      await text("已保存到学习笔记").waitFor();
      await button("关闭 AI 问答").click();
      await page.getByRole("tab",{name:"笔记",exact:true}).click();
      await text("对比学习笔记").waitFor();
      await page.locator("[data-card-notes]").getByRole("button",{name:"编辑"}).click();
      await page.locator("#note-body").fill("已编辑的对比笔记");
      await button("保存笔记").click();
      await text("已编辑的对比笔记").waitFor();
      await card("w0267","effect");
      await page.getByRole("tab",{name:"笔记",exact:true}).click();
      await text("已编辑的对比笔记").waitFor();
      await page.locator("[data-card-notes]").getByRole("button",{name:"删除"}).click();
      assert((await page.locator("#modal p").innerText()).includes("concern、effect"));
      await button("删除笔记").click();
      await text("我的笔记 · 0").waitFor();
      assert.equal((await get("words/w0481")).notes.length,0);

      await page.setViewportSize({width:390,height:828});
      await page.goto(base+"/#/learn");
      await page.locator(".recall-ipa").waitFor();
      const question=await learn();
      assert.equal(await page.locator(".recall-ipa").textContent(),question.ipa);
      await doubleClickWord(page.locator(".recall-box .prompt"),question.prompt);
      await lookup.getByRole("button",{name:"查看词卡"}).click();
      await page.locator("#lookup-card .headword").waitFor();
      assert.equal(await page.locator("#lookup-card .headword").textContent(),question.prompt);
      await page.locator("#lookup-card").getByRole("button",{name:"下一页",exact:true}).click();
      assert.equal(await page.locator("#lookup-card .word-page-count").textContent().then(s=>s.split(" / ")[0]),"2");
      assert(await page.locator("#lookup-card .word-tabs").evaluate(el=>el.offsetWidth<=390));
      await button("关闭词卡").click();
      await editPracticeNote();
      assert.equal((await learn()).token,question.token);
      await button("认识").waitFor();
      assert.deepEqual(errors,[]);
      console.log("Word card and tutor smoke passed: exam excerpt, typography, isolated drafts, manual topics, safe Markdown, shared notes, and practice lookup.");
      return;
    }
    if (process.env.CIJIAN_LOOKUP) {
      await page.setViewportSize({width:885,height:828});
      await page.locator(".task-card.learn").click();
      const current=await learn();
      await button("提示").click();
      assert.equal(await page.locator(".recall-box .prompt").evaluate(el=>getComputedStyle(el).fontSize),"50px");
      assert.equal(await page.locator("#practice-hint p").evaluate(el=>getComputedStyle(el).fontSize),"20px");
      assert(await page.locator(".recall-meta").getByRole("button",{name:"标熟"}).isVisible());
      await doubleClickWord(page.locator(".recall-box .prompt"),current.prompt);
      assert.equal(await lookup.locator(".lookup-source").innerText(),"考纲词书");
      await lookup.getByRole("button",{name:"加入单词本"}).click();
      await button("新建并收藏").click();
      await page.getByLabel("单词本名称").fill("查词测试 "+Date.now());
      await button("创建并收藏").click();
      assert.equal((await learn()).token,current.token);

      const irregular=await get("lookup",{word:"went",sentence:"We went home."});
      assert.equal(irregular.word,"go");
      const external=await get("lookup",{word:"counterfactual"});
      assert.equal(external.source,"dictionary");
      assert(external.senses.length>0);

      await page.goto(base+"/#/word/w0484");
      await page.locator(".headword").scrollIntoViewIfNeeded();
      await doubleClickWord(page.locator(".headword"),"effort");
      await lookup.getByRole("button",{name:"保存释义笔记"}).click();
      await page.locator("#note-preview strong").waitFor();
      assert.equal(await page.locator("#target-selected b").textContent(),"effort");
      await button("取消").click();
      await doubleClickWord(page.locator(".headword"),"effort");
      await lookup.getByRole("button",{name:"问 AI"}).click();
      assert.equal(await page.locator("#chat-context").textContent(),"effort");
      const dialog=page.locator("#assistant");
      await page.locator("#chat-question").fill("effort 和 effect 的区别");
      await dialog.getByRole("button",{name:"发送问题"}).click();
      await dialog.getByRole("button",{name:"提炼为记忆"}).click();
      await page.getByRole("heading",{name:"保存问答摘要"}).waitFor();
      const selected=page.locator("#target-selected b");
      assert.deepEqual((await selected.allTextContents()).sort(),["effect","effort"]);
      await page.getByRole("button",{name:"移除关联 effect"}).click();
      assert.equal(await selected.textContent(),"effort");
      await page.getByLabel("关联词条").fill("effect");
      await page.locator(".note-hits").getByText("effect",{exact:true}).click();
      await page.locator("#note-body").fill("# 比较两词\n\n- 记住语义");
      await button("保存笔记").click();
      await text("已保存到学习笔记").waitFor();
      await button("关闭 AI 问答").click();
      const notes=await get("notes");
      assert.equal(notes.items[0].words.length,2);
      for(const word of notes.items[0].words)
        assert.equal((await get("words/"+encodeURIComponent(word.id))).notes[0].id,notes.items[0].id);
      await page.goto(base+"/#/me");
      await page.getByRole("link",{name:/学习笔记/}).click();
      assert.equal(await page.locator(".saved-note").getAttribute("open"),null);
      await page.locator(".saved-note summary").click();
      await text("记住语义").waitFor();

      await page.setViewportSize({width:757,height:828});
      await page.goto(base+"/#/tests");
      assert.equal(await page.getByLabel("卷别").evaluate(el=>el.getBoundingClientRect().width),86);
      assert.equal(await page.getByLabel("篇数").evaluate(el=>el.getBoundingClientRect().width),52);
      await page.goto(base);
      assert.equal(await page.locator(".home-tests .button").first().evaluate(el=>getComputedStyle(el).fontSize),"20px");
      assert.equal(await page.locator(".home-tests .button").last().evaluate(el=>getComputedStyle(el).minHeight),"70px");
      assert.equal(await page.locator(".summary-note").count(),0);
      await page.setViewportSize({width:390,height:828});
      await page.goto(base+"/#/weekly-test");
      await button("开始每周真题").click();
      await page.locator("#assessment-answer").waitFor();
      const runId=new URL(page.url()).hash.split("/").at(-1);
      const exam=await get("tests/runs/"+runId);
      const answerField=page.locator("#assessment-answer");
      const draft=exam.items[0].options.length?answerField.getByRole("radio").first():answerField.locator("textarea");
      if(exam.items[0].options.length)await draft.check();else await draft.fill("译文草稿");
      const paragraph=page.locator(".exam-passage p,.exam-shared p").filter({hasText:/[A-Za-z]{3,}/}).first();
      await paragraph.scrollIntoViewIfNeeded();
      const visible=(await paragraph.innerText()).match(/[A-Za-z]{3,}/)[0];
      await doubleClickWord(paragraph,visible);
      assert.equal(await lookup.evaluate(el=>Math.round(el.getBoundingClientRect().bottom)),828);
      await lookup.getByRole("button",{name:"关闭查词"}).click();
      if(exam.items[0].options.length)assert(await draft.isChecked());else assert.equal(await draft.inputValue(),"译文草稿");

      const daily=await get("tests/daily",{});
      const dailyPath="tests/runs/"+daily.id;
      for (const item of daily.items) {
        await get(dailyPath+"/draft", {item_id:item.id,value:item.options[0]?.id||"misspelled"});
      }
      await get(dailyPath+"/submit",{});
      await page.goto(base+"#/tests/"+daily.id);
      const explanation=page.locator(".test-result[open] p").filter({hasText:/[A-Za-z]{3,}/}).first();
      await explanation.scrollIntoViewIfNeeded();
      await doubleClickWord(explanation,(await explanation.innerText()).match(/[A-Za-z]{3,}/)[0]);
      await lookup.getByRole("button",{name:"关闭查词"}).click();
      await page.locator(".test-result[open]").getByRole("button",{name:"加入单词本"}).first().click();
      await page.getByRole("heading",{name:"加入单词本"}).waitFor();
      assert.deepEqual(errors,[]);
      console.log("Lookup smoke passed: exact sizing, card, original passage, results, mobile sheet, collection and shared notes.");
      return;
    }
    if (process.env.CIJIAN_TESTS) {
      const before=await get("home");
      await page.getByRole("link", { name: /每日测试 · 10 题/ }).click();
      await button("开始每日测试").click();
      await page.locator("#assessment-answer").waitFor();
      const testId=new URL(page.url()).hash.split("/").at(-1);
      const first=await get("tests/runs/"+testId);
      assert.equal(first.items.length,10);
      await page.locator("#assessment-answer input[type=radio]").first().check();
      await page.reload();
      await page.locator("#assessment-answer input[type=radio]:checked").waitFor();
      for(const [index,item] of first.items.entries()){
        await page.locator('#assessment-answer[data-item="'+item.id+'"]').waitFor();
        if(item.options.length)await page.locator("#assessment-answer input[type=radio]").first().check();
        else await page.locator("#assessment-answer input[name=answer]:not([type=radio])").fill("sample");
        await button(index===9?"保存并交卷":"保存并继续").click();
      }
      await page.getByRole("heading",{name:"每日测试成绩"}).waitFor();
      await page.getByRole("link",{name:"首页",exact:true}).click();
      await page.getByRole("link",{name:/每周真题 · 1/}).click();
      await page.getByLabel("卷别").selectOption("mixed");
      await page.getByLabel("篇数").selectOption("5");
      await button("开始每周真题").click();
      await page.locator(".exam-material").waitFor();
      const weeklyId=new URL(page.url()).hash.split("/").at(-1);
      const weekly=await get("tests/runs/"+weeklyId);
      assert.equal(weekly.groups.length,5);
      assert(weekly.groups.every(group=>!group.analysis_url));
      const pdf=new URL(await page.getByRole("link",{name:/试卷 PDF/}).getAttribute("href"),base);
      const response=await page.request.get(pdf.href,{headers:{Range:"bytes=0-31"}});
      assert(response.ok());
      assert((await response.body()).toString("ascii",0,4)==="%PDF");
      for(const [index,item] of weekly.items.entries()){
        await page.locator('#assessment-answer[data-item="'+item.id+'"]').waitFor();
        if(item.options.length)await page.locator("#assessment-answer input[type=radio]").first().check();
        else await page.locator("#assessment-answer textarea").fill("我的译文");
        await button(index===weekly.items.length-1?"保存并交卷":"保存并继续").click();
      }
      await page.getByRole("heading",{name:"每周真题成绩"}).waitFor();
      assert(await page.getByRole("link",{name:/得意英语原题解析/}).count()>0);
      assert.deepEqual(await get("home"),before);
      assert.deepEqual(errors,[]);
      console.log("Assessment smoke passed: daily 10 items, resume, weekly five original groups, PDF and grading.");
      return;
    }
    if (process.env.CIJIAN_BROWSE) {
      await page.goto(base + "/#/words");
      const sort = page.getByRole("combobox", { name: "词表排序" });
      await sort.selectOption("alpha");
      const first = (await get("words?sort=alpha")).items;
      const second = (await get("words?sort=alpha&page=2")).items;
      await page.locator(`#word-row-${first.at(-1).id}`).click();
      await page.getByRole("link", { name: /下一词/ }).click();
      await page.getByRole("heading", { name: second[0].word, exact: true }).waitFor();
      await page.getByRole("link", { name: "返回词表" }).click();
      await page.locator("#word-row-" + second[0].id).waitFor();
      assert.equal(await sort.inputValue(), "alpha");
      await page.locator("#word-search").fill("curb");
      await page.getByRole("link", { name: /^curb / }).click();
      const source = page.getByRole("link", { name: /2026 英语一 · Text 4 · 第 2 段/ });
      assert.match(await source.getAttribute("href"), /\/papers\/2026-eng1\/text4\/#:~:text=/);
      assert(await page.locator(".example-en:visible").count()>=1);
      assert.equal(await page.getByRole("tab",{name:"真题",exact:true}).getAttribute("aria-selected"),"true");
      assert(await page.getByRole("button", { name: "上一词", exact: true }).isDisabled());
      assert(await page.getByRole("button", { name: "下一词", exact: true }).isDisabled());
      assert.deepEqual(errors, []);
      return;
    }
    if (process.env.CIJIAN_BATCH) {
      await page.locator(".task-card.learn").click();
      const learned=new Set();
      for (let index=0; index<30; index++) {
        await page.locator(".study-box .prompt").waitFor();
        const q=await learn();
        assert(q);
        assert.equal(await button("开始练习").count(), 0);
        await answer(q.type, true);
        if (q.round===3) learned.add(q.word_id);
        if (index===29) {
          await text("今日打卡完成").waitFor();
          await button("收下鼓励").click();
          await page.locator(".practice-card .headword").waitFor();
        }
        await button("继续").click();
      }
      await text("本组任务已完成").waitFor();
      assert.equal(learned.size, 10);
      assert.equal((await get("home")).learned, 10);
      assert.deepEqual(errors, []);
      console.log("Batch smoke passed: 10 words and 30 answers from one entrance.");
      return;
    }
    if (process.env.CIJIAN_REVIEW) {
      await page.locator(".task-card.review").click();
      await page.locator(".choice").first().waitFor();
      await editPracticeNote();
      const initial = [];
      for (const correct of [false, true, false]) {
        const q = await answer("meaning", correct, "review");
        assert.equal(q.round, 1);
        if(!initial.length){
          const pair=page.locator("section.feedback [data-action=collect-confusable]");
          await pair.click();
          await pair.getByText("取消加入易混词",{exact:true}).waitFor();
          assert.equal((await get("words/"+q.word_id)).personal_confusables.length,1);
          await pair.click();
          await button("加入本词的易混词").waitFor();
          assert.equal((await get("words/"+q.word_id)).personal_confusables.length,0);
        }
        initial.push(q.word_id);
        await button("继续").click();
        await page.locator(".choice").first().waitFor();
      }
      const review = async () => (await get("session", {mode:"review"})).question;
      const firstRetry = await review();
      assert.equal(firstRetry.round, 2);
      assert.equal(firstRetry.word_id, initial[0]);
      await page.reload();
      await page.locator(".choice").first().waitFor();
      assert.equal((await review()).token, firstRetry.token);
      await button("标熟").click();
      await page.locator(".practice-card .headword").waitFor();
      assert.equal(await page.locator(".practice-card .headword").textContent(), (await get("words/"+firstRetry.word_id)).word);
      await button("继续").click();
      await page.locator(".choice").first().waitFor();
      assert.equal((await review()).word_id, initial[2]);
      await answer("meaning", true, "review");
      await text("今日打卡完成").waitFor();
      const home = await get("home");
      assert.equal(home.reviewed, 2);
      assert.equal(home.marked, 1);
      assert.deepEqual(errors, []);
      console.log("Review smoke passed: initial batch, delayed misses, reload, familiar skip, check-in.");
      return;
    }
    if (process.env.CIJIAN_SCREENSHOT) await page.screenshot({ path: process.env.CIJIAN_SCREENSHOT + "/home.png" });

    await page.getByRole("link", { name: "词书", exact: true }).click();
    await page.getByRole("link", { name: "浏览词书" }).click();
    await text("共 5,530 个词条").waitFor();
    await page.getByRole("searchbox", { name: "搜索英文或中文释义" }).fill("adapt");
    await page.locator(".word-row").filter({ has: page.getByText("adapt", { exact: true }) }).click();
    await page.getByRole("heading", { name: "adapt", exact: true }).waitFor();
    await page.getByRole("tab",{name:"易混词",exact:true}).click();
    await page.getByText("adopt 是采纳办法", { exact: false }).waitFor();
    if (process.env.CIJIAN_SCREENSHOT) await page.screenshot({ path: process.env.CIJIAN_SCREENSHOT + "/word.png" });
    await button("标熟").click();
    await text("已标熟").waitFor();
    assert.equal(await page.getByRole("tab",{name:"易混词",exact:true}).getAttribute("aria-selected"),"true");
    await button("撤销").click();
    await button("标熟").waitFor();
    await page.getByRole("link", { name: "返回词表" }).click();
    assert.equal(await page.getByRole("searchbox").inputValue(), "adapt");

    await page.getByRole("link", { name: "首页", exact: true }).click();
    await button("每日计划").click();
    await page.getByLabel("每天新词数").fill("1");
    await button("保存计划").click();
    await page.waitForFunction(() => document.querySelector(".task-card.learn")?.textContent.includes("/ 1 词"));
    await page.locator(".task-card.learn").click();
    await button("认识").waitFor();
    assert(await button("笔记").isVisible());
    assert.equal(await page.locator("#practice-hint").innerText(), "");
    await button("提示").click();
    await page.locator("#practice-hint p").waitFor();
    await button("每日计划").click();
    await button("保存计划").click();
    await page.locator("#practice-hint p").waitFor();
    assert(await button("笔记").isVisible());
    await answer("recall", true);
    await editPracticeNote();
    await button("继续").click();
    const reverse = await learn();
    assert(["meaning","distinguish"].includes(reverse.type));
    if(reverse.type==="distinguish"){
      await page.locator(".prompt-senses li").first().waitFor();
      assert.equal(await page.locator(".prompt-senses li").count(), reverse.senses.length);
    }
    assert((await page.locator(".prompt").evaluate(el => parseFloat(getComputedStyle(el).fontSize))) <= 25);
    await answer(reverse.type, true);
    await button("继续").click();
    const q = await learn();
    await page.reload();
    await page.locator("#spelling-answer").waitFor();
    assert.equal((await learn()).token, q.token);
    await page.locator("#spelling-answer").fill("draft spelling");
    await editPracticeNote();
    assert.equal(await page.locator("#spelling-answer").inputValue(),"draft spelling");
    if (process.env.CIJIAN_SCREENSHOT) await page.screenshot({ path: process.env.CIJIAN_SCREENSHOT + "/practice.png" });
    await answer("spelling", false);

    await button("为什么错").click();
    await text("本地解析").waitFor();
    await button("提炼为记忆").click();
    await page.locator("#note-preview").getByText("记忆要点",{exact:true}).waitFor();
    await page.locator("#note-body").fill("错因示例：注意词义与语境");
    await button("保存笔记").click();
    await text("已保存到学习笔记").waitFor();
    await button("关闭 AI 问答").click();
    await button("继续").click();
    await button("认识").waitFor();
    const beforeMark=await learn();
    assert.equal(beforeMark.type, "recall");
    await button("提示").click();
    await page.locator("#practice-hint p").waitFor();

    await button("标熟").click();
    await text("今日打卡完成").waitFor();
    await button("收下鼓励").click();
    await page.locator(".practice-card .headword").waitFor();
    assert.equal(await page.locator(".headword").textContent(), (await get("words/"+beforeMark.word_id)).word);
    assert(await button("笔记").isVisible());
    assert.equal((await get("home")).marked, 1);
    assert.equal((await get("home")).checked, true);
    await button("撤销").click();
    await button("认识").waitFor();
    assert.equal((await learn()).token, beforeMark.token);
    assert(await page.locator("#practice-hint p").isVisible());
    assert.equal((await get("home")).checked, false);

    await page.getByRole("link", { name: "我的", exact: true }).click();
    await page.getByRole("link", { name: /学习笔记/ }).click();
    await page.locator(".saved-note").filter({hasText:"错因示例"}).locator("summary").click();
    await text("错因示例：注意词义与语境").waitFor();
    await page.locator(".saved-note").filter({hasText:"错因示例"}).getByRole("button", {name:"编辑"}).click();
    await page.locator("#note-body").fill("已编辑的学习笔记");
    await button("保存笔记").click();
    await page.locator(".saved-note").filter({hasText:"已编辑的学习笔记"}).waitFor();

    const modelCalls=[];
    mock = createServer(async (request, response) => {
      assert.equal(request.url, "/v1/chat/completions");
      const chunks=[];
      for await (const chunk of request) chunks.push(chunk);
      modelCalls.push(JSON.parse(Buffer.concat(chunks).toString()));
      response.writeHead(200, {"Content-Type":"application/json"});
      response.end(JSON.stringify({choices:[{message:{content:"模型连接成功的测试回复"}}]}));
    });
    await new Promise(resolve => mock.listen(0, "127.0.0.1", resolve));
    await page.getByRole("link", {name:"返回我的", exact:true}).click();
    await page.getByRole("link", {name:"模型设置", exact:true}).click();
    await page.getByLabel("API 地址").fill("http://127.0.0.1:"+mock.address().port+"/v1");
    await page.getByLabel("模型 ID").fill("test-model");
    await page.getByLabel("使用配置的模型").check();
    await button("测试连接").click();
    await text("连接成功，模型已返回回复。").waitFor();
    await button("保存设置").click();
    await text("已启用模型").waitFor();
    const reply = await get("ai/chat", {question:"Hello"});
    assert.equal(reply.mode, "online");

    const effort=(await get("words?q=effort")).items.find(word=>word.word==="effort");
    await page.evaluate(id=>{location.hash="#/word/"+id;},effort.id);
    await page.getByRole("heading",{name:"effort",exact:true}).waitFor();
    await button("AI 助教").click();
    assert.equal(await page.locator("#assistant").getByText("模型设置",{exact:true}).count(),0);
    const ask=async question=>{
      await page.locator("#chat-question").fill(question);
      await Promise.all([
        page.waitForResponse(response=>response.url().endsWith("/api/ai/chat")),
        button("发送问题").click(),
      ]);
      await page.waitForFunction(()=>!document.querySelector("#chat-send").disabled);
      return modelCalls.at(-1).messages;
    };
    const firstTopic=await ask("effort 的意思");
    assert(firstTopic[0].content.includes('"word": "effort"'));
    const pair=await ask("请告诉我adapt和adopt的区别");
    assert(pair[0].content.includes('"word": "adapt"'));
    assert(pair[0].content.includes('"word": "adopt"'));
    assert(!pair[0].content.includes('"word": "effort"'));
    assert.equal(pair.length,2);
    const followup=await ask("能再举个例子吗？");
    assert(followup.some(message=>message.content==="请告诉我adapt和adopt的区别"));
    await page.getByLabel("回答方式").selectOption("general");
    const general=await ask("请问适合怎样复习？");
    assert.equal(general.length,2);
    assert(!general[0].content.includes('"词卡"'));
    await page.getByLabel("回答方式").selectOption("words");
    const reopened=await ask("请说说adopt和adapt的区别");
    assert(reopened.some(message=>message.content==="能再举个例子吗？"));
    assert(!reopened.some(message=>message.content==="请问适合怎样复习？"));

    const mobile = await browser.newPage({ viewport: { width: 393, height: 852 }, isMobile: true });
    await mobile.goto(base);
    await mobile.getByRole("heading", { name: /今日[已未]打卡/ }).waitFor();
    const overflows = await mobile.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
    assert(!overflows, "mobile homepage overflows horizontally");
    if (process.env.CIJIAN_SCREENSHOT) await mobile.screenshot({ path: process.env.CIJIAN_SCREENSHOT + "/mobile.png" });
    assert.deepEqual(errors, []);
    console.log("Browser smoke passed: shelf, persistent exercises, AI notes, familiar/undo, mobile.");
  } finally {
    if (mock) mock.close();
    await browser.close();
  }
}

run().catch(error => { console.error(error); process.exitCode = 1; });

