export default {
  "title": "Managed care plans and county charts",
  "url": "https://medicaid.utah.gov/Managed-Care/",
  "reviewed": "2026-12-19",
  "scope": "Managed care · see separate integrated care rules for expansion members",
  "plans": [
    {
      "name": "Health Choice Utah",
      "phone": "877-358-8797",
      "materials": {
        "url": "https://doc.uhealthplan.utah.edu/health-choice-utah/member-handbook.pdf",
        "title": "Member handbook",
        "checked": "2026-12-19"
      },
      "authorization": {
        "url": "https://doc.uhealthplan.utah.edu/health-choice-utah/member-handbook.pdf",
        "title": "Member handbook",
        "checked": "2026-12-19",
        "services": {
          "Personal care attendant": "Prior approval required.",
          "Emergency care": "No prior approval."
        }
      },
      "extraBenefits": [
        {
          "url": "https://doc.uhealthplan.utah.edu/health-choice-utah/member-handbook.pdf",
          "title": "Health Choice Utah handbook",
          "checked": "2026-12-19",
          "topics": {
            "Pregnancy support": "The U Baby nursing team offers screening for high-risk delivery and help finding providers and community resources."
          }
        }
      ]
    },
    {
      "name": "Healthy U",
      "phone": "833-981-0212",
      "materials": {
        "url": "https://uhealthplan.utah.edu/medicaid",
        "title": "Member materials",
        "checked": "2026-12-19"
      },
      "authorization": {
        "title": "Approval rules",
        "url": "https://doc.uhealthplan.utah.edu/medicaid/pdf/member_handbook.pdf",
        "checked": "2026-12-19",
        "services": {
          "Out-of-network care": "If no network provider is available nearby, obtain approval for an outside provider. Emergency, other insurance and family planning rules differ.",
          "Family planning": "No referral needed for a provider who accepts Medicaid.",
          "Emergency care": "No prior approval."
        }
      },
      "extraBenefits": [
        {
          "url": "https://uhealthplan.utah.edu/providers/provider-manual",
          "title": "Pregnancy services",
          "checked": "2026-12-19",
          "topics": {
            "Pregnancy support": "Notify Healthy U about pregnancy to access U Baby Care. A nurse case manager answers questions and helps coordinate care."
          }
        }
      ]
    },
    {
      "name": "Molina Healthcare",
      "phone": "888-483-0760",
      "materials": {
        "url": "https://www.molinahealthcare.com/-/media/Molina/PublicWebsite/PDF/members/ut/en-us/Medicaid/UTMedicaidMemberHandbook2026_EN_R.ashx",
        "title": "Member handbook",
        "checked": "2026-12-19"
      },
      "authorization": {
        "title": "2026 service review guide",
        "url": "https://www.molinahealthcare.com/-/media/Molina/PublicWebsite/PDF/Providers/ut/medicaid/UTPAGuide2026_R.ashx",
        "checked": "2026-12-19",
        "services": {
          "Emergency care": "No prior approval.",
          "In-network office visit": "No prior approval for the visit itself.",
          "Referral to an in-network specialist": "No prior approval for the referral itself."
        }
      },
      "extraBenefits": [
        {
          "url": "https://www.molinahealthcare.com/members/ut/mem/wellnessrewards.aspx",
          "title": "Utah wellness rewards · 2024",
          "checked": "2026-12-19",
          "topics": {
            "Pregnancy support": "$65 for a prenatal visit before week 12 and $65 for a visit 1–12 weeks after giving birth. Confirm current incentives."
          }
        }
      ]
    },
    {
      "name": "SelectHealth Community Care",
      "phone": "800-538-5038",
      "materials": {
        "url": "https://selecthealth.org/medicaid/welcome-to-medicaid",
        "title": "Member materials",
        "checked": "2026-12-19"
      },
      "authorization": {
        "title": "Approval rules",
        "url": "https://selecthealth.org/medicaid/resources/emergency-care",
        "checked": "2026-12-19",
        "services": {
          "Emergency care": "No prior approval."
        }
      },
      "providerDirectory": {
        "title": "Find a Medicaid provider",
        "url": "https://selecthealth.org/medicaid/resources/find-a-doctor",
        "checked": "2026-12-19"
      },
      "extraBenefits": [
        {
          "url": "https://selecthealth.org/medicaid/resources/wellness-resources",
          "title": "SelectHealth wellness programs",
          "checked": "2026-12-19",
          "topics": {
            "Pregnancy support": "Healthy Beginnings offers nurse and care manager support. Ask about incentives after the first prenatal and postnatal visits."
          }
        }
      ],
      "additionalAuthorization": [
        {
          "title": "SelectHealth Medicaid handbook",
          "url": "https://selecthealth.org/content/dam/selecthealth/Medicaid/PDFs/medicaid-handbook.pdf",
          "checked": "2026-12-19",
          "services": {
            "Family planning": "No referral needed for a provider who accepts Medicaid, including outside the network."
          }
        }
      ]
    }
  ],
  "guide": {
    "title": "County choices in the Utah Medicaid Member Guide · page 11",
    "url": "https://medicaid-documents.dhhs.utah.gov/Documents/pdfs/UtahMedicaidMemberGuide.pdf"
  },
  "regions": [
    {
      "name": "Health plan required",
      "counties": [
        "49003",
        "49005",
        "49011",
        "49021",
        "49029",
        "49033",
        "49035",
        "49043",
        "49045",
        "49049",
        "49051",
        "49053",
        "49057"
      ],
      "plans": [
        "Health Choice Utah",
        "Healthy U",
        "Molina Healthcare",
        "SelectHealth Community Care"
      ],
      "note": "The county chart requires a health plan for this program."
    },
    {
      "name": "Fee-for-service option",
      "counties": [
        "49001",
        "49007",
        "49009",
        "49013",
        "49015",
        "49017",
        "49019",
        "49023",
        "49025",
        "49027",
        "49031",
        "49037",
        "49039",
        "49041",
        "49047",
        "49055"
      ],
      "plans": [
        "Health Choice Utah",
        "Healthy U",
        "Molina Healthcare",
        "SelectHealth Community Care"
      ],
      "note": "You may choose a health plan or the Medicaid fee-for-service network."
    }
  ]
};
