@case_id=TC-LOGIN-001
@requirement_id=REQ-LOGIN-001
@test_point_id=TP-LOGIN-001
@priority=P1
@type=ui
@executor=hercules
@env=web_test_env
@risk=low
@approval=auto
Feature: 用户登录

  Scenario: 已注册用户使用正确账号密码登录成功
    Given the user is on "https://test.example.com/login"
    And test data "normal_user_account" is available
    When the user enters the account phone number into the phone field
    And the user enters the account password into the password field
    And the user clicks the "登录" button
    Then the page URL should contain "/home"
    And the page should display the current user's display name

